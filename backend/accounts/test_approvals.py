import shutil
import tempfile
from datetime import date, timedelta
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from scheduling.models import CoachEvent, EventSeries, EventSignup
from sync.models import next_version

from .coaching import active_players
from .models import Link, Notification, ProfilePhoto, User
from .notify import describe
from .test_coaching import coach_team
from .tests import MEDIA_ROOT, photo_at

T = 2_000_000_000_000


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def link(manager, member):
    Link.objects.create(manager=manager, member=member, updated_at=timezone.now(), version=next_version())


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

    @override_settings(YOUTH_PROFILE_PHOTOS=True)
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

    def test_requests_hide_once_youth_pictures_are_off(self):
        with self.settings(YOUTH_PROFILE_PHOTOS=True):
            self.kid_client.put('/api/auth/photo/', {'photo': photo()}, format='multipart')
            request_id = client_for(self.parent).get('/api/notifications/').data['notifications'][0]['pendingPhoto']['id']
        self.assertEqual(self.kinds(self.parent), [])
        self.assertEqual(client_for(self.parent).get('/api/notifications/').data['unread'], 0)
        res = client_for(self.parent).post(f'/api/auth/photo-requests/{request_id}/', {'answer': 'approve'}, format='json')
        self.assertEqual(res.status_code, 403)

    @override_settings(YOUTH_PROFILE_PHOTOS=True)
    def test_parents_set_a_youths_picture_right_away(self):
        client_for(self.parent).put(f'/api/auth/photo/?userId={self.kid.pk}', {'photo': photo()}, format='multipart')
        self.assertTrue(ProfilePhoto.objects.filter(user=self.kid).exists())

    @override_settings(YOUTH_PROFILE_PHOTOS=True)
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
        # Under 18 they have no public coach page.
        self.assertEqual(APIClient().get('/api/people/coach/tess/').status_code, 404)

    def test_they_cant_add_players(self):
        self.approve()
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
        coach_team(self.teen, self.little, role='assistant')
        self.assertEqual(active_players(self.teen), {self.little.pk})
        # A parent can turn it off too.
        client_for(self.parent).delete(f'/api/auth/junior-coach/?userId={self.teen.pk}')
        self.teen.refresh_from_db()
        self.assertFalse(self.teen.is_junior_coach or self.teen.is_coach)
        self.assertEqual(active_players(self.teen), set())
        self.assertEqual(client_for(self.other_parent).delete(f'/api/auth/junior-coach/?userId={self.teen.pk}').status_code, 404)


class EventAskTests(TestCase):
    def setUp(self):
        from scheduling.models import CoachLocation
        from teams.models import Team, TeamMember, TeamStaff

        self.parent = User.objects.create_user('sam@example.com', None, first_name='Sam', is_parent=True)
        self.grandma = User.objects.create_user('gran@example.com', None, first_name='Gran', is_parent=True)
        self.coach = User.objects.create_user('pat@example.com', None, first_name='Pat', is_coach=True)
        self.kid = User.objects.create_user(None, None, first_name='Kim', type=User.Type.YOUTH)
        link(self.parent, self.kid)
        link(self.grandma, self.kid)
        self.kid_client = client_for(self.kid)
        team = Team.objects.create(name='Blue', created_by=self.coach)
        TeamStaff.objects.create(team=team, user=self.coach, role='head_coach')
        TeamMember.objects.create(team=team, player=self.kid)
        self.day = (timezone.localdate() + timedelta(days=3)).isoformat()
        body = {'kind': 'other', 'title': 'Super Party', 'date': self.day, 'start': 1080, 'end': 1200}
        self.team_event = client_for(self.coach).post(f'/api/teams/{team.id}/events/', body, format='json').data['events'][0]['id']
        park = CoachLocation.objects.create(coach=self.coach, name='Roxbury Park')
        body = {'title': 'Skills Clinic', 'date': self.day, 'start': 840, 'end': 960, 'locationId': park.id, 'minAge': 8, 'maxAge': 12}
        self.coach_event = client_for(self.coach).post('/api/events/', body, format='json').data['id']

    def waiting(self, user):
        return client_for(user).get('/api/notifications/?waiting=1').data['notifications']

    def answer(self, user, ask_id, answer='approve'):
        return client_for(user).post(f'/api/auth/event-asks/{ask_id}/', {'answer': answer}, format='json')

    def mine(self):
        return self.kid_client.get(f'/api/team-events/{self.team_event}/').data['events'][0]['yours'][0]

    def test_a_youth_asks_for_an_rsvp_and_a_parent_approves(self):
        self.assertEqual((self.mine()['askParent'], self.mine()['asked']), (True, None))
        url = f'/api/team-events/{self.team_event}/ask/'
        self.assertEqual(self.kid_client.put(url, {'answer': 'maybe'}, format='json').status_code, 200)
        # Asking again changes what they asked, without asking again.
        self.kid_client.put(url, {'answer': 'going'}, format='json')
        self.assertEqual(self.mine()['asked'], 'going')
        [ask] = [n['eventAsk'] for n in self.waiting(self.parent)]
        self.assertEqual((ask['answer'], ask['teamEvent']['title'], ask['youth']['firstName']), ('going', 'Super Party', 'Kim'))
        self.assertEqual(len(self.waiting(self.grandma)), 1)
        self.assertEqual(self.answer(self.coach, ask['id']).status_code, 404)
        self.assertEqual(self.answer(self.parent, ask['id']).data['status'], 'approved')
        self.assertEqual((self.mine()['answer'], self.mine()['asked']), ('going', None))
        # Either parent settles it for both, and the youth is told.
        self.assertEqual(self.waiting(self.grandma), [])
        self.assertEqual(self.answer(self.grandma, ask['id'], 'decline').status_code, 400)
        notices = client_for(self.kid).get('/api/notifications/').data['notifications']
        self.assertEqual([(n['kind'], n['eventAsk']['status']) for n in notices], [('event_ask_answered', 'approved')])

    def test_a_parent_answering_on_the_page_settles_it(self):
        self.kid_client.put(f'/api/team-events/{self.team_event}/ask/', {'answer': 'going'}, format='json')
        client_for(self.grandma).put(f'/api/team-events/{self.team_event}/rsvp/', {'playerId': self.kid.id, 'answer': 'not_going'}, format='json')
        self.assertEqual(self.mine()['answer'], 'not_going')
        self.assertEqual(self.waiting(self.parent), [])
        ask = client_for(self.parent).get('/api/notifications/').data['notifications'][0]['eventAsk']
        self.assertEqual(ask['status'], 'answered')

    def test_taking_it_back_and_canceled_events(self):
        url = f'/api/team-events/{self.team_event}/ask/'
        self.kid_client.put(url, {'answer': 'going'}, format='json')
        self.kid_client.delete(url)
        self.assertEqual((self.mine()['asked'], self.waiting(self.parent)), (None, []))
        self.kid_client.put(url, {'answer': 'going'}, format='json')
        client_for(self.coach).delete(f'/api/team-events/{self.team_event}/')
        # Nothing left to answer once the event is canceled.
        self.assertEqual(self.waiting(self.parent), [])
        ask = client_for(self.parent).get('/api/notifications/').data['notifications']
        self.assertEqual([n['eventAsk']['status'] for n in ask if n['eventAsk']], ['over', 'canceled'])
        self.assertEqual(self.kid_client.put(url, {'answer': 'going'}, format='json').status_code, 400)

    def test_youth_who_answer_for_themselves_and_parents_dont_ask(self):
        self.assertEqual(client_for(self.parent).put(f'/api/team-events/{self.team_event}/ask/', {'answer': 'going'}, format='json').status_code, 403)
        self.kid.can_rsvp = True
        self.kid.save()
        res = client_for(self.kid).put(f'/api/team-events/{self.team_event}/ask/', {'answer': 'going'}, format='json')
        self.assertEqual(res.data['error'], 'You can answer for yourself.')
        loner = User.objects.create_user(None, None, first_name='Lo', type=User.Type.YOUTH)
        res = client_for(loner).put(f'/api/events/{self.coach_event}/ask/', format='json')
        self.assertIn('Ask a parent to join', res.data['error'])

    def test_a_youth_asks_to_be_signed_up_for_a_coachs_event(self):
        url = f'/api/events/{self.coach_event}/ask/'
        page = self.kid_client.put(url, format='json').data
        self.assertEqual([(p['askParent'], p['asked']) for p in page['people']], [(True, True)])
        [ask] = [n['eventAsk'] for n in self.waiting(self.parent)]
        # We don't know Kim's age, so approving confirms it.
        self.assertEqual((ask['coachEvent']['title'], ask['confirmAge']), ('Skills Clinic', True))
        self.assertEqual(self.answer(self.parent, ask['id']).status_code, 200)
        page = self.kid_client.get(f'/api/events/{self.coach_event}/page/').data
        self.assertEqual([(p['signupId'] is not None, p['asked']) for p in page['people']], [(True, False)])
        self.assertEqual(self.kid_client.put(url, format='json').data['error'], 'Kim is already signed up.')

    def told(self):
        return self.kid_client.get('/api/notifications/').data['notifications']

    def test_a_youth_is_told_once_when_a_parent_signs_them_up(self):
        sign_up = lambda who: client_for(who).post(
            f'/api/events/{self.coach_event}/signups/', {'personId': self.kid.id, 'confirmAge': True}, format='json')
        # Asked for, and signed up on the event's page instead of answered from Notifications.
        self.kid_client.put(f'/api/events/{self.coach_event}/ask/', format='json')
        self.assertEqual(sign_up(self.grandma).status_code, 201)
        [note] = self.told()
        self.assertEqual((note['kind'], note['coachEvent']['title'], note['series']), ('event_signed_up', 'Skills Clinic', None))
        self.assertEqual(note['signedUpBy']['id'], self.grandma.id)
        # The other parent is told too, but not the one who did it.
        others = Notification.objects.filter(kind='event_signed_up').exclude(user=self.kid)
        self.assertEqual([n.user for n in others], [self.parent])
        self.assertIn('signed Kim up for Skills Clinic with', describe(others[0])[0])
        said, path = describe(Notification.objects.get(user=self.kid))
        self.assertIn('signed you up for Skills Clinic with', said)
        self.assertIn('at 2:00 PM.', said)
        self.assertEqual(path, note['coachEvent']['path'])

    def test_a_youth_isnt_told_twice_or_about_signing_themselves_up(self):
        self.kid_client.put(f'/api/events/{self.coach_event}/ask/', format='json')
        self.answer(self.parent, self.waiting(self.parent)[0]['eventAsk']['id'])
        self.assertEqual([n['kind'] for n in self.told()], ['event_ask_answered'])
        # Approving signs them up, which the other parent is told.
        self.assertEqual([n.user for n in Notification.objects.filter(kind='event_signed_up')], [self.grandma])
        EventSignup.objects.all().delete()
        Notification.objects.all().delete()
        self.kid.can_rsvp = True
        self.kid.save()
        res = client_for(self.kid).post(
            f'/api/events/{self.coach_event}/signups/', {'personId': self.kid.id, 'confirmAge': True}, format='json')
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(self.told(), [])
        # Their parents are.
        notes = Notification.objects.filter(kind='event_signed_up')
        self.assertEqual({n.user for n in notes}, {self.parent, self.grandma})
        self.assertIn('Kim signed up for Skills Clinic with', describe(notes[0])[0])

    def test_a_youth_is_told_once_about_a_whole_series(self):
        series = EventSeries.objects.create(
            every='day', weekdays=[], until=timezone.localdate() + timedelta(days=5), signup=EventSeries.Signup.ALL)
        first = CoachEvent.objects.get(pk=self.coach_event)
        CoachEvent.objects.filter(pk=first.pk).update(series=series)
        first.refresh_from_db()
        first.pk, first.slug, first.date = None, None, first.date + timedelta(days=1)
        first._state.adding = True
        first.save()
        # Signed up from its second date, they're told about it from the first.
        res = client_for(self.parent).post(
            f'/api/events/{first.pk}/signups/', {'personId': self.kid.id, 'confirmAge': True}, format='json')
        self.assertEqual(res.status_code, 201, res.data)
        [note] = self.told()
        self.assertEqual((note['coachEvent']['id'], note['series']['id']), (self.coach_event, series.id))
        self.assertIn('every date from', describe(Notification.objects.get(user=self.kid))[0])

    def test_a_youth_outside_the_ages_cant_ask(self):
        self.kid.birth_date = date(timezone.localdate().year - 5, 1, 1)
        self.kid.save()
        res = self.kid_client.put(f'/api/events/{self.coach_event}/ask/', format='json')
        self.assertIn('this event is for', res.data['error'])

    def test_declining(self):
        self.kid_client.put(f'/api/events/{self.coach_event}/ask/', format='json')
        ask = self.waiting(self.grandma)[0]['eventAsk']
        self.assertEqual(self.answer(self.grandma, ask['id'], 'decline').data['status'], 'declined')
        page = self.kid_client.get(f'/api/events/{self.coach_event}/page/').data
        self.assertEqual([(p['signupId'], p['asked']) for p in page['people']], [(None, False)])
