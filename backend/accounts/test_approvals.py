import shutil
import tempfile
from datetime import date
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from sync.models import next_version

from .models import CoachRequest, Link, ProfilePhoto, User
from .tests import MEDIA_ROOT, photo_at

T = 2_000_000_000_000


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def link(manager, member, role=Link.Role.PARENT):
    Link.objects.create(manager=manager, member=member, role=role, updated_at=timezone.now(), version=next_version())


def photo(color='red'):
    out = BytesIO()
    Image.new('RGB', (20, 20), color).save(out, 'JPEG')
    return SimpleUploadedFile('photo.jpg', out.getvalue())


def years_ago(years):
    today = timezone.localdate()
    return date(today.year - years, 1, 1)


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class YouthApprovalTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_ROOT, ignore_errors=True)

    def setUp(self):
        self.parent = User.objects.create_user('sam@example.com', None, first_name='Sam', is_parent=True)
        self.grandma = User.objects.create_user('gran@example.com', None, first_name='Gran', is_parent=True)
        self.kid = User.objects.create_user(
            'kid@example.com', None, first_name='Kim', last_name='Park', username='kim', type=User.Type.YOUTH, birth_date=years_ago(16)
        )
        link(self.parent, self.kid)
        link(self.grandma, self.kid)
        self.kid_client = client_for(self.kid)

    def kinds(self, user):
        return [n['kind'] for n in client_for(user).get('/api/notifications/').data['notifications']]

    def edit_self(self, updated_at=T, **fields):
        record = {'id': self.kid.pk, 'firstName': 'Kim', 'lastName': 'Park', 'type': 'youth', 'email': 'kid@example.com', 'updatedAt': updated_at} | fields
        return self.kid_client.post('/api/sync/', {'cursor': 0, 'changes': {'users': [record]}}, format='json').data

    def test_youth_cant_change_their_name_username_email_phone_or_sports(self):
        def reason(updated_at, **fields):
            return self.edit_self(updated_at, **fields)['rejected'][0]['reason']

        self.assertEqual(reason(T, firstName='Kimberly'), 'Ask a parent to change your name.')
        self.assertEqual(reason(T + 1, username='kimmy'), 'Ask a parent to change your username.')
        self.assertEqual(reason(T + 2, email='kim2@example.com'), 'Ask a parent to change your email.')
        self.assertEqual(reason(T + 3, phone='555-123-4567'), 'Ask a parent to change your phone number.')
        self.assertEqual(reason(T + 4, sports=['soccer']), 'Ask a parent to change your sports.')
        # Saving their profile as it is works.
        self.assertEqual(self.edit_self(T + 5, username='kim', email='KID@example.com', phone='', sports=[])['rejected'], [])
        # A parent can change them.
        record = {'id': self.kid.pk, 'firstName': 'Kim', 'lastName': 'Park', 'type': 'youth', 'email': 'kim2@example.com',
                  'phone': '555-123-4567', 'sports': ['soccer'], 'updatedAt': T + 6}
        res = client_for(self.parent).post('/api/sync/', {'cursor': 0, 'changes': {'users': [record]}}, format='json')
        self.assertEqual(res.data['rejected'], [])
        self.kid.refresh_from_db()
        self.assertEqual((self.kid.email, self.kid.phone, self.kid.sports), ('kim2@example.com', '+15551234567', ['soccer']))

    def test_a_youths_new_picture_waits_for_a_parent(self):
        res = self.kid_client.put('/api/auth/photo/', {'photo': photo()}, format='multipart')
        self.assertEqual((res.data['photo'], res.data['waiting']), (None, True))
        self.assertEqual((self.kinds(self.parent), self.kinds(self.grandma)), (['profile_photo_request'], ['profile_photo_request']))
        self.assertTrue(self.kid_client.get('/api/auth/me/').data['photoWaiting'])
        # A newer one replaces it.
        self.kid_client.put('/api/auth/photo/', {'photo': photo('blue')}, format='multipart')
        notes = client_for(self.parent).get('/api/notifications/').data['notifications']
        newest = notes[0]['pendingPhoto']
        self.assertEqual([n['pendingPhoto']['status'] for n in notes], ['pending', 'replaced'])
        self.assertEqual(client_for(self.kid).post(f'/api/auth/photo-requests/{newest["id"]}/', {'answer': 'approve'}, format='json').status_code, 404)
        client_for(self.grandma).post(f'/api/auth/photo-requests/{newest["id"]}/', {'answer': 'approve'}, format='json')
        # It's a copy of the picture they chose, at an address of its own.
        approved = self.kid_client.get('/api/auth/photo/').data['photo']
        self.assertNotEqual(approved, newest['photo'])
        self.assertEqual(photo_at(approved), photo_at(newest['photo']))
        self.assertEqual(self.kinds(self.kid), ['profile_photo_answered'])
        # Once answered, it doesn't wait for the other parent anymore.
        self.assertEqual(client_for(self.parent).get('/api/notifications/').data['unread'], 0)

    def test_parents_set_a_youths_picture_right_away(self):
        client_for(self.parent).put(f'/api/auth/photo/?userId={self.kid.pk}', {'photo': photo()}, format='multipart')
        self.assertTrue(ProfilePhoto.objects.filter(user=self.kid).exists())

    def test_a_youth_without_a_parent_cant_change_their_picture(self):
        Link.objects.filter(member=self.kid).update(deleted=True)
        self.assertIn('Ask a parent to join', self.kid_client.put('/api/auth/photo/', {'photo': photo()}, format='multipart').data['error'])


class JuniorCoachTests(TestCase):
    def setUp(self):
        self.parent = User.objects.create_user('sam@example.com', None, first_name='Sam', is_parent=True)
        self.other_parent = User.objects.create_user('jo@example.com', None, first_name='Jo', is_parent=True)
        self.teen = User.objects.create_user(
            'teen@example.com', None, first_name='Tess', username='tess', type=User.Type.YOUTH, birth_date=years_ago(16)
        )
        self.little = User.objects.create_user(None, None, first_name='Lee', type=User.Type.YOUTH, birth_date=years_ago(8))
        link(self.parent, self.teen)
        link(self.other_parent, self.little)
        self.teen_client = client_for(self.teen)

    def approve(self):
        self.assertEqual(self.teen_client.post('/api/auth/junior-coach/').status_code, 201)
        note = client_for(self.parent).get('/api/notifications/').data['notifications'][0]
        self.assertEqual(note['kind'], 'junior_coach_request')
        client_for(self.parent).post(f'/api/auth/junior-coach-requests/{note["juniorCoachRequest"]["id"]}/', {'answer': 'approve'}, format='json')
        self.teen.refresh_from_db()

    def test_at_16_with_a_parents_ok(self):
        younger = User.objects.create_user(None, None, first_name='Ty', type=User.Type.YOUTH, birth_date=years_ago(15))
        link(self.parent, younger)
        self.assertEqual(client_for(younger).post('/api/auth/junior-coach/').status_code, 403)
        self.approve()
        self.assertTrue(self.teen.is_junior_coach and self.teen.is_coach)
        me = self.teen_client.get('/api/auth/me/').data
        self.assertEqual((me['juniorCoach'], me['juniorCoachWaiting']), (True, False))
        self.assertEqual(self.teen_client.get('/api/notifications/').data['notifications'][0]['kind'], 'junior_coach_answered')
        # They have a coach page.
        self.assertEqual(APIClient().get('/api/people/coach/tess/').data['user']['juniorCoach'], True)

    def test_parents_ask_them_to_coach_but_they_cant_add_players(self):
        self.approve()
        res = client_for(self.other_parent).post('/api/coach-requests/', {'coachId': self.teen.pk, 'youthId': self.little.pk}, format='json')
        self.assertEqual(res.status_code, 201)
        self.teen_client.post(f'/api/coach-requests/{res.data["id"]}/', {'answer': 'accept'}, format='json')
        self.assertTrue(Link.objects.filter(manager=self.teen, member=self.little, role='coach', deleted=False).exists())
        res = self.teen_client.post('/api/auth/youth/', {'firstName': 'New', 'birthDate': '2016-01-01'}, format='json')
        self.assertEqual(res.status_code, 403)

    def test_teams_take_them_only_as_assistant_coaches(self):
        from teams.models import Team, TeamStaff

        self.approve()
        self.assertEqual(self.teen_client.post('/api/teams/', {'name': 'Mine'}, format='json').status_code, 403)
        coach = User.objects.create_user('pat@example.com', None, first_name='Pat', is_coach=True)
        team = Team.objects.create(name='Blue', created_by=coach)
        TeamStaff.objects.create(team=team, user=coach, role='head_coach')
        add = lambda role: client_for(coach).post(f'/api/teams/{team.id}/staff/', {'identifier': 'tess', 'role': role}, format='json')
        self.assertIn('only be an assistant', add('head_coach').data['error'])
        self.assertEqual(add('assistant').status_code, 201)

    def test_turning_it_off_ends_their_coaching(self):
        self.approve()
        link(self.teen, self.little, Link.Role.COACH)
        CoachRequest.objects.create(coach=self.teen, youth=self.little, requested_by=self.other_parent)
        # A parent can turn it off too.
        client_for(self.parent).delete(f'/api/auth/junior-coach/?userId={self.teen.pk}')
        self.teen.refresh_from_db()
        self.assertFalse(self.teen.is_junior_coach or self.teen.is_coach)
        self.assertFalse(Link.objects.filter(manager=self.teen, deleted=False).exists())
        self.assertEqual(CoachRequest.objects.get().status, 'canceled')
        self.assertEqual(client_for(self.other_parent).delete(f'/api/auth/junior-coach/?userId={self.teen.pk}').status_code, 404)
