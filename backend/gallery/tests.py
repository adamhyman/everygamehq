import shutil
import tempfile
from datetime import date
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from accounts.test_coaching import coach_team
from teams.models import TeamMember
from accounts.models import Link, Notification, User
from sync.models import next_version

from .models import AbuseReport, Media, MediaTag
from .photos import MAX_SIDE


def image_bytes(fmt, size=(40, 20), mode='RGB', **save):
    """A real image file in that format (Pillow's name for it, like 'JPEG' or 'HEIF')."""
    out = BytesIO()
    Image.new(mode, size, 'red').save(out, fmt, **save)
    return out.getvalue()


JPEG = image_bytes('JPEG')
MP4 = b'\x00\x00\x00\x18ftypmp42' + b'\x00' * 100

MEDIA_ROOT = tempfile.mkdtemp()


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def link(manager, member):
    Link.objects.create(manager=manager, member=member, updated_at=timezone.now(), version=next_version())


def kinds(user):
    return [n['kind'] for n in client_for(user).get('/api/notifications/').data['notifications']]


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class GalleryTestCase(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_ROOT, ignore_errors=True)

    def setUp(self):
        self.alex = User.objects.create_user('alex@example.com', None, first_name='Alex', is_player=True, username='alex',
                                             birth_date=date(1990, 1, 1))
        self.sam = User.objects.create_user('sam@example.com', None, first_name='Sam', is_parent=True, username='sam')
        self.coach = User.objects.create_user('coach@example.com', None, first_name='Cam', is_coach=True)
        self.kid = User.objects.create_user(None, None, first_name='Kim', type=User.Type.YOUTH, username='kim')
        self.riley = User.objects.create_user('riley@example.com', None, first_name='Riley', is_player=True, username='riley')
        link(self.sam, self.kid)
        coach_team(self.coach, self.kid)

    def upload(self, user, data=JPEG, name='photo.jpg', tags=(), expect=201, caption='', sport=None):
        """tags are users, or (user, role) to tag someone as a player or a coach."""
        file = SimpleUploadedFile(name, data)
        tags = ','.join(f'{t[0].id}:{t[1]}' if isinstance(t, tuple) else str(t.id) for t in tags)
        fields = {'file': file, 'caption': caption, 'tags': tags} | ({'sport': sport} if sport else {})
        res = client_for(user).post('/api/media/', fields, format='multipart')
        self.assertEqual(res.status_code, expect, res.data)
        return res.data


class MediaTests(GalleryTestCase):
    def test_coach_adds_photos_to_their_own_page(self):
        # The website's coach page uploads with the coach tagged as a coach, so it shows there right away.
        self.alex.is_coach = True
        self.alex.save()
        media = self.upload(self.alex, tags=[(self.alex, 'coach')])
        self.assertEqual(media['tags'][0]['status'], 'accepted')
        coach_page = client_for(self.sam).get('/api/people/coach/alex/').data
        self.assertEqual([m['id'] for m in coach_page['photos']], [media['id']])
        # Not on their player page.
        self.assertEqual(client_for(self.sam).get('/api/people/player/alex/').data['photos'], [])
        client_for(self.alex).delete(f'/api/media/{media["id"]}/')
        self.assertEqual(client_for(self.sam).get('/api/people/coach/alex/').data['photos'], [])

    def test_upload_a_photo_and_anyone_can_see_it(self):
        media = self.upload(self.alex, caption='Game winner')
        self.assertEqual((media['kind'], media['caption']), ('photo', 'Game winner'))
        res = APIClient().get(media['fileUrl'])
        self.assertEqual(res.status_code, 200)
        self.assertEqual(Image.open(BytesIO(b''.join(res.streaming_content))).format, 'JPEG')
        self.assertEqual(client_for(self.alex).get('/api/media/').data['uploads'][0]['id'], media['id'])

    def test_videos_and_bad_files(self):
        self.assertEqual(self.upload(self.alex, MP4, 'clip.mp4')['kind'], 'video')
        self.upload(self.alex, b'hello', 'notes.txt', expect=400)
        # Starts like a JPEG but isn't one.
        res = self.upload(self.alex, b'\xff\xd8\xff\xe0' + b'\x00' * 100, expect=400)
        self.assertIn("couldn't be read", res['error'])

    def saved(self, media):
        """The stored file of an upload, opened."""
        return Image.open(Media.objects.get(pk=media['id']).file.open('rb'))

    def test_heic_avif_and_webp_photos_are_saved_as_jpeg(self):
        for fmt, name in [('HEIF', 'IMG_0001.HEIC'), ('AVIF', 'photo.avif'), ('WEBP', 'photo.webp')]:
            media = self.upload(self.alex, image_bytes(fmt), name)
            self.assertEqual(media['kind'], 'photo', fmt)
            saved = Media.objects.get(pk=media['id'])
            self.assertEqual((saved.content_type, saved.file.name[-4:]), ('image/jpeg', '.jpg'), fmt)
            self.assertEqual(self.saved(media).format, 'JPEG', fmt)

    def test_photos_are_turned_upright_shrunk_and_lose_their_location(self):
        exif = Image.Exif()
        exif[0x0112] = 6  # taken with the phone turned sideways
        exif.get_ifd(0x8825)[2] = (37.0, 46.0, 30.0)  # a GPS latitude
        media = self.upload(self.alex, image_bytes('JPEG', (4000, 3000), exif=exif))
        saved = self.saved(media)
        self.assertEqual(saved.size, (MAX_SIDE * 3 // 4, MAX_SIDE))
        self.assertEqual(dict(saved.getexif()), {})

    def test_see_through_photos_stay_png_and_gifs_are_kept_as_they_are(self):
        media = self.upload(self.alex, image_bytes('PNG', mode='RGBA'), 'logo.png')
        self.assertEqual(self.saved(media).format, 'PNG')
        gif = image_bytes('GIF')
        media = self.upload(self.alex, gif, 'funny.gif')
        self.assertEqual(Media.objects.get(pk=media['id']).file.read(), gif)

    def test_who_you_can_tag(self):
        names = [p['name'] for p in client_for(self.coach).get('/api/media/taggable/').data]
        self.assertEqual(names, ['Cam', 'Kim'])
        # Only themselves: other players aren't their children or players they coach.
        names = [p['name'] for p in client_for(self.alex).get('/api/media/taggable/').data]
        self.assertEqual(names, ['Alex'])
        # Sam is only a parent, so can't be tagged.
        self.assertIn('Only players and coaches', self.upload(self.alex, tags=[self.sam], expect=400)['error'])
        self.upload(self.alex, tags=[self.riley], expect=400)
        self.upload(self.alex, tags=[self.coach], expect=400)
        self.assertEqual(Media.objects.count(), 0)

    def test_tagging_someone_asks_them(self):
        # Sam's child Kim is coached by Cam.
        media = self.upload(self.sam, tags=[self.coach])
        self.assertEqual(media['tags'][0]['status'], 'pending')
        notes = client_for(self.coach).get('/api/notifications/').data
        tag = next(n for n in notes['notifications'] if n['kind'] == 'media_tag')['mediaTag']
        self.assertEqual(tag['media']['id'], media['id'])
        self.assertEqual(client_for(self.sam).post(f'/api/media-tags/{tag["id"]}/', {'answer': 'accept'}, format='json').status_code, 403)
        res = client_for(self.coach).post(f'/api/media-tags/{tag["id"]}/', {'answer': 'accept'}, format='json')
        self.assertEqual(res.data['status'], 'accepted')
        self.assertEqual([m['id'] for m in client_for(self.coach).get('/api/media/').data['tagged']], [media['id']])

    def test_coach_tags_a_youth_and_the_parent_answers(self):
        media = self.upload(self.coach, tags=[self.kid])
        self.assertEqual(kinds(self.sam), ['media_tag'])
        self.assertEqual(kinds(self.kid), [])
        tag_id = media['tags'][0]['id']
        self.assertEqual(client_for(self.kid).post(f'/api/media-tags/{tag_id}/', {'answer': 'accept'}, format='json').status_code, 403)
        client_for(self.sam).post(f'/api/media-tags/{tag_id}/', {'answer': 'decline'}, format='json')
        self.assertEqual(MediaTag.objects.get().status, 'declined')
        self.assertEqual(client_for(self.sam).get('/api/media/').data['tagged'], [])

    def test_tagging_an_earlier_upload(self):
        media = self.upload(self.sam)
        res = client_for(self.sam).post(f'/api/media/{media["id"]}/tags/', {'userId': self.coach.id}, format='json')
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual([(t['person']['firstName'], t['status']) for t in res.data['tags']], [('Cam', 'pending')])
        self.assertIn('media_tag', kinds(self.coach))
        # Not twice, not someone they can't tag, and only on their own uploads.
        self.assertEqual(client_for(self.sam).post(f'/api/media/{media["id"]}/tags/', {'userId': self.coach.id}, format='json').status_code, 400)
        self.assertEqual(client_for(self.sam).post(f'/api/media/{media["id"]}/tags/', {'userId': self.riley.id}, format='json').status_code, 400)
        self.assertEqual(client_for(self.coach).post(f'/api/media/{media["id"]}/tags/', {'userId': self.coach.id}, format='json').status_code, 404)

    def test_parent_tagging_their_own_child_is_accepted_right_away(self):
        media = self.upload(self.sam, tags=[self.kid])
        self.assertEqual([t['status'] for t in media['tags']], ['accepted'])
        self.assertEqual(Notification.objects.count(), 0)

    def test_tagged_as_a_player_or_a_coach(self):
        self.assertIn("isn't a coach", self.upload(self.alex, tags=[(self.alex, 'coach')], expect=400)['error'])
        self.alex.is_coach = True
        self.alex.save()
        roles = {p['name']: p['roles'] for p in client_for(self.alex).get('/api/media/taggable/').data}
        self.assertEqual(roles, {'Alex': ['player', 'coach']})
        # Someone who is both has to be tagged as one or the other.
        self.assertIn('player or as a coach', self.upload(self.alex, tags=[self.alex], expect=400)['error'])
        media = self.upload(self.alex, tags=[(self.alex, 'coach')])
        self.assertEqual([(t['person']['firstName'], t['role']) for t in media['tags']], [('Alex', 'coach')])
        later = self.upload(self.alex)
        res = client_for(self.alex).post(f'/api/media/{later["id"]}/tags/', {'userId': self.alex.id, 'role': 'player'}, format='json')
        self.assertEqual(res.data['tags'][0]['role'], 'player')

    def test_photos_show_on_the_page_for_the_role_they_were_tagged_as(self):
        both = User.objects.create_user('pat@example.com', None, first_name='Pat', is_player=True, is_coach=True, username='pat', birth_date=date(1990, 1, 1))
        # Pat coaches Sam's child, so Sam can tag Pat as a coach.
        coach_team(both, self.kid)
        as_coach = self.upload(self.sam, tags=[both], caption='Coaching')
        page = lambda role: [m['caption'] for m in APIClient().get(f'/api/people/{role}/pat/').data['photos']]
        # Not until Pat accepts.
        self.assertEqual(page('coach'), [])
        client_for(both).post(f'/api/media-tags/{as_coach["tags"][0]["id"]}/', {'answer': 'accept'}, format='json')
        self.upload(both, tags=[(both, 'player')], caption='Playing')
        self.assertEqual((page('coach'), page('player')), (['Coaching'], ['Playing']))
        # Not once it's deleted.
        client_for(self.sam).delete(f'/api/media/{as_coach["id"]}/')
        self.assertEqual(page('coach'), [])

    def test_parent_tags_their_childs_coach(self):
        # Sam's child Kim is coached by Cam.
        people = {p['name']: p['roles'] for p in client_for(self.sam).get('/api/media/taggable/').data}
        self.assertEqual(people, {'Cam': ['coach'], 'Kim': ['player']})
        media = self.upload(self.sam, tags=[self.coach])
        self.assertEqual((media['tags'][0]['role'], media['tags'][0]['status']), ('coach', 'pending'))
        # The coach answers for themselves.
        self.assertEqual(kinds(self.coach), ['media_tag'])
        # Even if the coach also plays, a parent tags them only as their child's coach.
        self.coach.is_player = True
        self.coach.save()
        self.assertIn("child's coach", self.upload(self.sam, tags=[(self.coach, 'player')], expect=400)['error'])
        # Not once they stop coaching the child.
        TeamMember.objects.filter(player=self.kid).update(left_at=timezone.now())
        self.upload(self.sam, tags=[self.coach], expect=400)

    def test_photos_have_a_sport_and_only_people_in_it_can_be_tagged(self):
        # Without the multi-sport beta, every photo is basketball.
        self.assertEqual(self.upload(self.alex)['sport'], 'basketball')
        self.assertEqual(self.upload(self.alex, sport='soccer', expect=400)['error'], 'Choose a sport from the list.')
        self.coach.beta_features = ['multisport']
        self.coach.sports = ['basketball', 'soccer']
        self.coach.save()
        sports = {p['name']: p['sports'] for p in client_for(self.coach).get('/api/media/taggable/').data}
        self.assertEqual(sports, {'Cam': ['basketball', 'soccer'], 'Kim': ['basketball']})
        res = self.upload(self.coach, sport='soccer', tags=[self.kid], expect=400)
        self.assertEqual(res['error'], "Kim isn't set up for soccer, so they can't be tagged in soccer photos.")
        self.assertEqual(self.upload(self.coach, sport='soccer', tags=[self.coach])['tags'][0]['status'], 'accepted')
        # Tagging an earlier upload follows the same rule.
        media = self.upload(self.coach, sport='soccer')
        res = client_for(self.coach).post(f'/api/media/{media["id"]}/tags/', {'userId': self.kid.id}, format='json')
        self.assertEqual(res.status_code, 400)

    def test_pages_show_photos_of_the_sports_someone_has_now(self):
        self.alex.beta_features = ['multisport']
        self.alex.sports = ['basketball', 'soccer']
        self.alex.save()
        self.upload(self.alex, tags=[self.alex], caption='Hoops')
        self.upload(self.alex, tags=[self.alex], caption='Goal', sport='soccer')
        page = lambda: [(m['caption'], m['sport']) for m in APIClient().get('/api/people/player/alex/').data['photos']]
        self.assertEqual(page(), [('Goal', 'soccer'), ('Hoops', 'basketball')])
        # Turning soccer off hides its photos; turning it back on shows them again.
        self.alex.sports = ['basketball']
        self.alex.save()
        self.assertEqual(page(), [('Hoops', 'basketball')])

    # Youth have no public page, so this shows one to see what it would list.
    @override_settings(PUBLIC_PAGE_MIN_AGE=None)
    def test_youth_photos_wait_for_a_parent(self):
        media = self.upload(self.coach, tags=[self.kid])
        self.assertEqual(media['tags'][0]['role'], 'player')
        page = lambda: APIClient().get('/api/people/player/kim/').data['photos']
        self.assertEqual(page(), [])
        client_for(self.sam).post(f'/api/media-tags/{media["tags"][0]["id"]}/', {'answer': 'accept'}, format='json')
        self.assertEqual([m['id'] for m in page()], [media['id']])

    def test_youth_without_a_parent_cant_be_tagged(self):
        lone = User.objects.create_user(None, None, first_name='Lou', type=User.Type.YOUTH)
        coach_team(self.coach, lone)
        res = self.upload(self.coach, tags=[lone], expect=400)
        self.assertIn('parent', res['error'])

    def test_deleting_hides_it_but_keeps_the_file(self):
        media = self.upload(self.alex)
        self.assertEqual(client_for(self.sam).delete(f'/api/media/{media["id"]}/').status_code, 404)
        self.assertEqual(client_for(self.alex).delete(f'/api/media/{media["id"]}/').status_code, 204)
        self.assertEqual(APIClient().get(media['fileUrl']).status_code, 404)
        self.assertEqual(client_for(self.alex).get('/api/media/').data['uploads'], [])
        saved = Media.objects.get()
        self.assertTrue(saved.deleted)
        self.assertTrue(saved.file.storage.exists(saved.file.name))
        # Its tags' notifications go away too.
        media = self.upload(self.coach, tags=[self.kid])
        client_for(self.coach).delete(f'/api/media/{media["id"]}/')
        self.assertEqual(client_for(self.sam).get('/api/notifications/').data, {'notifications': [], 'unread': 0})

    def test_reporting_hides_it_until_reviewed(self):
        media = self.upload(self.alex)
        report = {'reason': 'bullying', 'details': 'Not me'}
        res = client_for(self.riley).post(f'/api/media/{media["id"]}/report/', report, format='json')
        self.assertEqual(res.status_code, 201)
        self.assertEqual(APIClient().get(media['fileUrl']).status_code, 404)
        self.assertEqual((AbuseReport.objects.get().category, AbuseReport.objects.get().reason), ('bullying', 'Not me'))
        # A reason has to be chosen.
        res = client_for(self.sam).post(f'/api/media/{media["id"]}/report/', {'details': 'Hmm'}, format='json')
        self.assertEqual(res.data['error'], "Choose why you're reporting it.")
        self.assertIsNone(client_for(self.alex).get('/api/media/').data['uploads'][0]['fileUrl'])

    def test_admin_shows_reported_photos_again(self):
        media = self.upload(self.alex)
        client_for(self.sam).post(f'/api/media/{media["id"]}/report/', {'reason': 'other'}, format='json')
        admin = User.objects.create_superuser('admin@example.com', 'pw-12345678')
        self.client.force_login(admin)
        self.assertEqual(self.client.get(f'/admin/gallery/media/{media["id"]}/change/').status_code, 200)
        report = AbuseReport.objects.get()
        self.client.post('/admin/gallery/abusereport/', {'action': 'show_again', '_selected_action': [report.id]})
        self.assertFalse(Media.objects.get().hidden)
