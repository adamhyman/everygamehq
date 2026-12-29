import time
from unittest import mock

from accounts.models import User
from gallery.models import AbuseReport, Media
from gallery.tests import GalleryTestCase, client_for

from .models import StaffAction
from .views import FILE_LINK_SECONDS


class ReportsPageTests(GalleryTestCase):
    def setUp(self):
        super().setUp()
        self.staff = User.objects.create_user('ann@everygamehq.com', None, first_name='Ann', is_moderator=True)
        self.media = self.upload(self.alex)
        res = client_for(self.sam).post(f'/api/media/{self.media["id"]}/report/', {'reason': 'Not appropriate'}, format='json')
        self.assertEqual(res.status_code, 201)

    def page(self, user=None, expect=200):
        res = client_for(user or self.staff).get('/api/staff/reports/')
        self.assertEqual(res.status_code, expect)
        return res.data

    def act(self, action, expect=200):
        res = client_for(self.staff).post(f'/api/staff/media/{self.media["id"]}/', {'action': action}, format='json')
        self.assertEqual(res.status_code, expect, res.data)
        return res.data

    def test_only_staff_see_the_reports_page(self):
        for user in (self.alex, self.sam):
            self.page(user, expect=404)
            self.assertEqual(client_for(user).get('/api/staff/reports/waiting/').status_code, 404)
        self.assertEqual(client_for(self.staff).get('/api/staff/reports/waiting/').data, {'waiting': 1})
        self.assertTrue(client_for(self.staff).get('/api/auth/me/').data['staff'])
        self.assertFalse(client_for(self.sam).get('/api/auth/me/').data['staff'])

    def test_a_reported_photo_waits_with_who_reported_it_and_why(self):
        [photo] = self.page()['photos']
        self.assertEqual((photo['uploadedBy']['firstName'], photo['kind']), ('Alex', 'photo'))
        [report] = photo['reports']
        self.assertEqual((report['reportedBy']['firstName'], report['reason']), ('Sam', 'Not appropriate'))

    def test_staff_open_hidden_photos_with_a_link_that_expires(self):
        url = self.page()['photos'][0]['fileUrl']
        self.assertEqual(self.client.get(url).status_code, 200)
        # Without it, or for another photo, it's hidden.
        self.assertEqual(self.client.get(f'/api/media/{self.media["id"]}/file/').status_code, 404)
        other = self.upload(self.alex)
        Media.objects.filter(pk=other['id']).update(hidden=True)
        token = url.split('staff=')[1]
        self.assertEqual(self.client.get(f'/api/media/{other["id"]}/file/?staff={token}').status_code, 404)
        # An hour later it stops working.
        with mock.patch('django.core.signing.time.time', return_value=time.time() + FILE_LINK_SECONDS + 5):
            self.assertEqual(self.client.get(url).status_code, 404)

    def test_showing_it_again(self):
        page = self.act('show')
        self.assertEqual((page['photos'], page['waiting']), ([], 0))
        self.assertFalse(Media.objects.get(pk=self.media['id']).hidden)
        self.assertTrue(AbuseReport.objects.get().reviewed)
        [done] = page['done']
        self.assertEqual((done['action'], done['staff']['firstName'], done['person']['firstName']), ('show_media', 'Ann', 'Alex'))

    def test_keeping_it_removed_and_turning_off_the_uploader(self):
        page = self.act('turnOff')
        self.assertTrue(Media.objects.get(pk=self.media['id']).hidden)
        self.alex.refresh_from_db()
        self.assertFalse(self.alex.is_active)
        # Turned off by EveryGameHQ, so logging in doesn't turn it back on.
        self.assertIsNone(self.alex.deactivated_at)
        self.assertEqual([d['action'] for d in page['done']], ['turn_off', 'keep_media'])
        self.assertEqual(StaffAction.objects.count(), 2)

    def test_a_new_report_after_review_waits_again(self):
        self.act('show')
        client_for(self.riley).post(f'/api/media/{self.media["id"]}/report/', {'reason': 'Spam'}, format='json')
        self.assertTrue(Media.objects.get(pk=self.media['id']).hidden)
        [photo] = self.page()['photos']
        self.assertEqual([r['reason'] for r in photo['reports']], ['Spam'])
        self.assertEqual(self.act('dance', expect=400)['error'], 'Choose show it again, keep it removed, or turn off their account.')
