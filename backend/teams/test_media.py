import shutil
import tempfile
from datetime import date
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from accounts.models import Link, User
from sync.models import next_version

from .models import Team, TeamMember, TeamStaff

MEDIA_ROOT = tempfile.mkdtemp()


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def jpeg():
    out = BytesIO()
    Image.new('RGB', (40, 20), 'red').save(out, 'JPEG')
    return SimpleUploadedFile('photo.jpg', out.getvalue())


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class TeamMediaTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_ROOT, ignore_errors=True)

    def setUp(self):
        self.coach = User.objects.create_user('pat@example.com', None, first_name='Pat', is_coach=True)
        self.manager = User.objects.create_user('mo@example.com', None, first_name='Mo', is_parent=True)
        self.parent = User.objects.create_user('sam@example.com', None, first_name='Sam', is_parent=True)
        self.other_parent = User.objects.create_user('jo@example.com', None, first_name='Jo', is_parent=True)
        self.stranger = User.objects.create_user('st@example.com', None, first_name='St', is_parent=True)
        self.kim = User.objects.create_user(None, None, first_name='Kim', type=User.Type.YOUTH, birth_date=date(2015, 5, 1))
        self.lee = User.objects.create_user(None, None, first_name='Lee', type=User.Type.YOUTH, birth_date=date(2015, 1, 1))
        for parent, kid in [(self.parent, self.kim), (self.other_parent, self.lee)]:
            Link.objects.create(manager=parent, member=kid, role='parent', updated_at=timezone.now(), version=next_version())
        self.team = Team.objects.create(name='Westside Travel', created_by=self.coach)
        TeamStaff.objects.create(team=self.team, user=self.coach, role='head_coach')
        TeamStaff.objects.create(team=self.team, user=self.manager, role='manager')
        for kid in (self.kim, self.lee):
            TeamMember.objects.create(team=self.team, player=kid)

    def add(self, user, expect=201, caption=''):
        res = client_for(user).post(f'/api/teams/{self.team.id}/media/', {'file': jpeg(), 'caption': caption}, format='multipart')
        self.assertEqual(res.status_code, expect, res.data)
        return res.data

    def captions(self, user):
        return [(m['media']['caption'], m['status']) for m in client_for(user).get(f'/api/teams/{self.team.id}/media/').data['media']]

    def kinds(self, user):
        return [n['kind'] for n in client_for(user).get('/api/notifications/').data['notifications']]

    def test_families_photos_wait_for_a_coach(self):
        self.add(self.parent, caption='Kim scoring')
        # Only the coaches and whoever added it see it while it waits.
        self.assertEqual(self.captions(self.parent), [('Kim scoring', 'pending')])
        self.assertEqual(self.captions(self.other_parent), [])
        self.assertEqual(self.captions(self.coach), [('Kim scoring', 'pending')])
        self.assertEqual((self.kinds(self.coach), self.kinds(self.manager)), (['team_media_submitted'], ['team_media_submitted']))
        post = client_for(self.coach).get(f'/api/teams/{self.team.id}/media/').data['media'][0]
        self.assertEqual(client_for(self.other_parent).put(f'/api/team-media/{post["id"]}/', {'answer': 'approve'}, format='json').status_code, 403)
        # The manager approves too.
        client_for(self.manager).put(f'/api/team-media/{post["id"]}/', {'answer': 'approve'}, format='json')
        self.assertEqual(self.captions(self.other_parent), [('Kim scoring', 'approved')])
        self.assertEqual(self.kinds(self.parent), ['team_media_answered'])
        # Once answered, the other coaches' notices about it don't wait for them anymore.
        self.assertEqual(client_for(self.coach).get('/api/notifications/').data['unread'], 0)

    def test_declined_photos_are_only_seen_by_whoever_added_them(self):
        self.add(self.parent, caption='Blurry')
        post = client_for(self.coach).get(f'/api/teams/{self.team.id}/media/').data['media'][0]
        client_for(self.coach).put(f'/api/team-media/{post["id"]}/', {'answer': 'decline'}, format='json')
        self.assertEqual((self.captions(self.coach), self.captions(self.other_parent)), ([], []))

    def test_coaches_photos_show_right_away(self):
        self.add(self.coach, caption='Team photo')
        self.assertEqual(self.captions(self.other_parent), [('Team photo', 'approved')])
        self.assertEqual(self.kinds(self.manager), [])

    def test_only_the_team_adds_photos(self):
        self.add(self.stranger, expect=404)
        res = client_for(self.parent).post(f'/api/teams/{self.team.id}/media/', {'file': SimpleUploadedFile('a.txt', b'hello')}, format='multipart')
        self.assertEqual(res.status_code, 400)

    def test_taking_photos_off(self):
        self.add(self.coach, caption='Mine')
        self.add(self.parent, caption='Theirs')
        posts = {m['media']['caption']: m for m in client_for(self.parent).get(f'/api/teams/{self.team.id}/media/').data['media']}
        self.assertEqual((posts['Mine']['canRemove'], posts['Theirs']['canRemove']), (False, True))
        self.assertEqual(client_for(self.parent).delete(f'/api/team-media/{posts["Mine"]["id"]}/').status_code, 403)
        client_for(self.parent).delete(f'/api/team-media/{posts["Theirs"]["id"]}/')
        client_for(self.coach).delete(f'/api/team-media/{posts["Mine"]["id"]}/')
        self.assertEqual(self.captions(self.coach), [])
