import shutil
import tempfile
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from accounts.models import Link, Notification, User
from sync.models import next_version

from .models import AbuseReport, Friendship, Media, MediaTag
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


def link(manager, member, role):
    Link.objects.create(manager=manager, member=member, role=role, updated_at=timezone.now(), version=next_version())


def kinds(user):
    return [n['kind'] for n in client_for(user).get('/api/notifications/').data['notifications']]


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class GalleryTestCase(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_ROOT, ignore_errors=True)

    def setUp(self):
        self.alex = User.objects.create_user('alex@example.com', None, first_name='Alex', is_player=True, username='alex')
        self.sam = User.objects.create_user('sam@example.com', None, first_name='Sam', is_parent=True, username='sam')
        self.coach = User.objects.create_user('coach@example.com', None, first_name='Cam', is_coach=True)
        self.kid = User.objects.create_user(None, None, first_name='Kim', type=User.Type.YOUTH, username='kim')
        self.riley = User.objects.create_user('riley@example.com', None, first_name='Riley', is_player=True, username='riley')
        link(self.sam, self.kid, Link.Role.PARENT)
        link(self.coach, self.kid, Link.Role.COACH)

    def befriend(self, a, b):
        friendship_id = client_for(a).post('/api/friends/', {'userId': b.id}, format='json').data['id']
        client_for(b).post(f'/api/friends/{friendship_id}/', {'answer': 'accept'}, format='json')

    def upload(self, user, data=JPEG, name='photo.jpg', tags=(), expect=201, caption='', sport=None):
        """tags are users, or (user, role) to tag someone as a player or a coach."""
        file = SimpleUploadedFile(name, data)
        tags = ','.join(f'{t[0].id}:{t[1]}' if isinstance(t, tuple) else str(t.id) for t in tags)
        fields = {'file': file, 'caption': caption, 'tags': tags} | ({'sport': sport} if sport else {})
        res = client_for(user).post('/api/media/', fields, format='multipart')
        self.assertEqual(res.status_code, expect, res.data)
        return res.data


class FriendTests(GalleryTestCase):
    def test_ask_by_username_and_accept(self):
        res = client_for(self.alex).post('/api/friends/', {'username': 'SAM'}, format='json')
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(kinds(self.sam), ['friend_request'])
        self.assertEqual(client_for(self.alex).get('/api/friends/').data['sent'][0]['to']['firstName'], 'Sam')
        # Only Sam can answer.
        self.assertEqual(client_for(self.alex).post(f'/api/friends/{res.data["id"]}/', {'answer': 'accept'}, format='json').status_code, 403)
        res = client_for(self.sam).post(f'/api/friends/{res.data["id"]}/', {'answer': 'accept'}, format='json')
        self.assertEqual(res.data['status'], 'accepted')
        self.assertEqual(kinds(self.alex), ['friend_accepted'])
        self.assertEqual([f['firstName'] for f in client_for(self.alex).get('/api/friends/').data['friends']], ['Sam'])
        self.assertEqual(client_for(self.sam).get('/api/notifications/').data['unread'], 0)

    def test_one_request_either_way_and_not_yourself(self):
        client_for(self.alex).post('/api/friends/', {'userId': self.sam.id}, format='json')
        self.assertEqual(client_for(self.sam).post('/api/friends/', {'userId': self.alex.id}, format='json').status_code, 409)
        self.assertEqual(client_for(self.alex).post('/api/friends/', {'userId': self.alex.id}, format='json').status_code, 400)
        self.assertEqual(client_for(self.alex).post('/api/friends/', {'username': 'nobody'}, format='json').status_code, 404)

    def test_take_back_and_unfriend(self):
        friendship_id = client_for(self.alex).post('/api/friends/', {'userId': self.sam.id}, format='json').data['id']
        self.assertEqual(client_for(self.alex).delete(f'/api/friends/{friendship_id}/').data['status'], 'canceled')
        self.assertEqual(kinds(self.sam), [])
        self.befriend(self.alex, self.sam)
        friendship_id = Friendship.objects.get(status='accepted').id
        self.assertEqual(client_for(self.sam).delete(f'/api/friends/{friendship_id}/').data['status'], 'ended')
        self.assertEqual(client_for(self.alex).get('/api/friends/').data['friends'], [])

    def test_requests_to_a_youth_go_to_their_parent(self):
        friendship_id = client_for(self.alex).post('/api/friends/', {'userId': self.kid.id}, format='json').data['id']
        self.assertEqual(kinds(self.sam), ['friend_request'])
        self.assertEqual(client_for(self.kid).post(f'/api/friends/{friendship_id}/', {'answer': 'accept'}, format='json').status_code, 403)
        self.assertEqual(client_for(self.sam).post(f'/api/friends/{friendship_id}/', {'answer': 'accept'}, format='json').data['status'], 'accepted')

    def test_a_youths_requests_wait_for_their_parent(self):
        friendship_id = client_for(self.kid).post('/api/friends/', {'userId': self.alex.id}, format='json').data['id']
        self.assertEqual(kinds(self.sam), ['friend_approval'])
        self.assertEqual(kinds(self.alex), [])
        # The coach isn't a parent, so can't approve.
        self.assertEqual(client_for(self.coach).post(f'/api/friends/{friendship_id}/', {'answer': 'accept'}, format='json').status_code, 404)
        client_for(self.sam).post(f'/api/friends/{friendship_id}/', {'answer': 'accept'}, format='json')
        self.assertEqual(kinds(self.alex), ['friend_request'])
        client_for(self.alex).post(f'/api/friends/{friendship_id}/', {'answer': 'accept'}, format='json')
        # The youth's parents hear about it.
        self.assertIn('friend_accepted', kinds(self.sam))

    def test_youth_without_a_parent_cant_have_friend_requests(self):
        lone = User.objects.create_user(None, None, first_name='Lou', type=User.Type.YOUTH)
        self.assertEqual(client_for(self.alex).post('/api/friends/', {'userId': lone.id}, format='json').status_code, 400)
        self.assertEqual(client_for(lone).post('/api/friends/', {'userId': self.alex.id}, format='json').status_code, 400)

    def test_person_page_shows_the_friendship(self):
        self.alex.is_coach = True
        self.alex.save()
        page = client_for(self.sam).get('/api/people/coach/alex/').data
        self.assertIsNone(page['friendship'])
        client_for(self.sam).post('/api/friends/', {'userId': self.alex.id}, format='json')
        page = client_for(self.sam).get('/api/people/coach/alex/').data
        self.assertEqual((page['friendship']['status'], page['friendship']['sentByYou']), ('pending', True))


class MediaTests(GalleryTestCase):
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
        self.befriend(self.alex, self.sam)
        self.befriend(self.alex, self.riley)
        names = [p['name'] for p in client_for(self.coach).get('/api/media/taggable/').data]
        self.assertEqual(names, ['Cam', 'Kim'])
        # Sam is a friend, but only a parent, so can't be tagged.
        names = [p['name'] for p in client_for(self.alex).get('/api/media/taggable/').data]
        self.assertEqual(names, ['Alex', 'Riley'])
        self.assertIn('Only players and coaches', self.upload(self.alex, tags=[self.sam], expect=400)['error'])
        # Not friends, not their child, not someone they coach.
        self.upload(self.alex, tags=[self.coach], expect=400)
        self.assertEqual(Media.objects.count(), 0)

    def test_tagging_a_friend_asks_them(self):
        self.befriend(self.alex, self.riley)
        media = self.upload(self.alex, tags=[self.riley])
        self.assertEqual(media['tags'][0]['status'], 'pending')
        notes = client_for(self.riley).get('/api/notifications/').data
        tag = next(n for n in notes['notifications'] if n['kind'] == 'media_tag')['mediaTag']
        self.assertEqual(tag['media']['id'], media['id'])
        self.assertEqual(client_for(self.alex).post(f'/api/media-tags/{tag["id"]}/', {'answer': 'accept'}, format='json').status_code, 403)
        res = client_for(self.riley).post(f'/api/media-tags/{tag["id"]}/', {'answer': 'accept'}, format='json')
        self.assertEqual(res.data['status'], 'accepted')
        self.assertEqual([m['id'] for m in client_for(self.riley).get('/api/media/').data['tagged']], [media['id']])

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
        self.befriend(self.alex, self.riley)
        media = self.upload(self.alex)
        res = client_for(self.alex).post(f'/api/media/{media["id"]}/tags/', {'userId': self.riley.id}, format='json')
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual([(t['person']['firstName'], t['status']) for t in res.data['tags']], [('Riley', 'pending')])
        self.assertIn('media_tag', kinds(self.riley))
        # Not twice, not someone they can't tag, and only on their own uploads.
        self.assertEqual(client_for(self.alex).post(f'/api/media/{media["id"]}/tags/', {'userId': self.riley.id}, format='json').status_code, 400)
        self.assertEqual(client_for(self.alex).post(f'/api/media/{media["id"]}/tags/', {'userId': self.coach.id}, format='json').status_code, 400)
        self.assertEqual(client_for(self.riley).post(f'/api/media/{media["id"]}/tags/', {'userId': self.riley.id}, format='json').status_code, 404)

    def test_parent_tagging_their_own_child_is_accepted_right_away(self):
        media = self.upload(self.sam, tags=[self.kid])
        self.assertEqual([t['status'] for t in media['tags']], ['accepted'])
        self.assertEqual(Notification.objects.count(), 0)

    def test_tagged_as_a_player_or_a_coach(self):
        both = User.objects.create_user('pat@example.com', None, first_name='Pat', is_player=True, is_coach=True, username='pat')
        self.befriend(self.alex, both)
        roles = {p['name']: p['roles'] for p in client_for(self.alex).get('/api/media/taggable/').data}
        self.assertEqual(roles, {'Alex': ['player'], 'Pat': ['player', 'coach']})
        # Someone who is both has to be tagged as one or the other.
        self.assertIn('player or as a coach', self.upload(self.alex, tags=[both], expect=400)['error'])
        self.assertIn("isn't a coach", self.upload(self.alex, tags=[(self.alex, 'coach')], expect=400)['error'])
        media = self.upload(self.alex, tags=[(both, 'coach'), self.alex])
        self.assertEqual([(t['person']['firstName'], t['role']) for t in media['tags']], [('Pat', 'coach'), ('Alex', 'player')])
        later = self.upload(self.alex)
        res = client_for(self.alex).post(f'/api/media/{later["id"]}/tags/', {'userId': both.id, 'role': 'player'}, format='json')
        self.assertEqual(res.data['tags'][0]['role'], 'player')

    def test_photos_show_on_the_page_for_the_role_they_were_tagged_as(self):
        both = User.objects.create_user('pat@example.com', None, first_name='Pat', is_player=True, is_coach=True, username='pat')
        self.befriend(self.alex, both)
        as_coach = self.upload(self.alex, tags=[(both, 'coach')], caption='Coaching')
        as_player = self.upload(self.alex, tags=[(both, 'player')], caption='Playing')
        page = lambda role: [m['caption'] for m in APIClient().get(f'/api/people/{role}/pat/').data['photos']]
        # Not until Pat accepts.
        self.assertEqual((page('coach'), page('player')), ([], []))
        for media in (as_coach, as_player):
            client_for(both).post(f'/api/media-tags/{media["tags"][0]["id"]}/', {'answer': 'accept'}, format='json')
        self.assertEqual((page('coach'), page('player')), (['Coaching'], ['Playing']))
        # Not once it's deleted.
        client_for(self.alex).delete(f'/api/media/{as_coach["id"]}/')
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
        Link.objects.filter(manager=self.coach).update(deleted=True)
        self.upload(self.sam, tags=[self.coach], expect=400)

    def test_photos_have_a_sport_and_only_people_in_it_can_be_tagged(self):
        # Without the multi-sport beta, every photo is basketball.
        self.assertEqual(self.upload(self.alex)['sport'], 'basketball')
        self.assertEqual(self.upload(self.alex, sport='soccer', expect=400)['error'], 'Choose a sport from the list.')
        self.befriend(self.alex, self.riley)
        self.alex.beta_features = ['multisport']
        self.alex.sports = ['basketball', 'soccer']
        self.alex.save()
        sports = {p['name']: p['sports'] for p in client_for(self.alex).get('/api/media/taggable/').data}
        self.assertEqual(sports, {'Alex': ['basketball', 'soccer'], 'Riley': ['basketball']})
        res = self.upload(self.alex, sport='soccer', tags=[self.riley], expect=400)
        self.assertEqual(res['error'], "Riley isn't set up for soccer, so they can't be tagged in soccer photos.")
        self.assertEqual(self.upload(self.alex, sport='soccer', tags=[self.alex])['tags'][0]['status'], 'accepted')
        # Tagging an earlier upload follows the same rule.
        media = self.upload(self.alex, sport='soccer')
        res = client_for(self.alex).post(f'/api/media/{media["id"]}/tags/', {'userId': self.riley.id}, format='json')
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

    def test_youth_photos_wait_for_a_parent(self):
        media = self.upload(self.coach, tags=[self.kid])
        self.assertEqual(media['tags'][0]['role'], 'player')
        page = lambda: APIClient().get('/api/people/player/kim/').data['photos']
        self.assertEqual(page(), [])
        client_for(self.sam).post(f'/api/media-tags/{media["tags"][0]["id"]}/', {'answer': 'accept'}, format='json')
        self.assertEqual([m['id'] for m in page()], [media['id']])

    def test_youth_without_a_parent_cant_be_tagged(self):
        lone = User.objects.create_user(None, None, first_name='Lou', type=User.Type.YOUTH)
        link(self.coach, lone, Link.Role.COACH)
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
        self.befriend(self.alex, self.riley)
        media = self.upload(self.alex, tags=[self.riley])
        res = client_for(self.riley).post(f'/api/media/{media["id"]}/report/', {'reason': 'Not me'}, format='json')
        self.assertEqual(res.status_code, 201)
        self.assertEqual(APIClient().get(media['fileUrl']).status_code, 404)
        self.assertEqual(AbuseReport.objects.get().reason, 'Not me')
        self.assertIsNone(client_for(self.alex).get('/api/media/').data['uploads'][0]['fileUrl'])

    def test_admin_shows_reported_photos_again(self):
        media = self.upload(self.alex)
        client_for(self.sam).post(f'/api/media/{media["id"]}/report/', {}, format='json')
        admin = User.objects.create_superuser('admin@example.com', 'pw-12345678')
        self.client.force_login(admin)
        self.assertEqual(self.client.get(f'/admin/gallery/media/{media["id"]}/change/').status_code, 200)
        report = AbuseReport.objects.get()
        self.client.post('/admin/gallery/abusereport/', {'action': 'show_again', '_selected_action': [report.id]})
        self.assertFalse(Media.objects.get().hidden)
