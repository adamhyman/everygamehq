import time
from unittest import mock

from django.test import TestCase
from django.utils import timezone

from accounts import push
from accounts.models import Link, Notification, PushDevice, User
from accounts.test_coaching import coach_team
from gallery.models import AbuseReport, Media
from gallery.tests import GalleryTestCase, client_for
from sync.models import next_version
from teams.models import Team, TeamMedia, TeamStaff

from .models import StaffAction
from .views import FILE_LINK_SECONDS


class ReportsPageTests(GalleryTestCase):
    def setUp(self):
        super().setUp()
        self.staff = User.objects.create_user('ann@everygamehq.com', None, first_name='Ann', is_moderator=True)
        self.media = self.upload(self.alex)
        res = client_for(self.sam).post(f'/api/media/{self.media["id"]}/report/', {'reason': 'not_for_kids', 'details': 'Not appropriate'}, format='json')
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
        self.assertEqual(
            (report['reportedBy']['firstName'], report['reasonLabel'], report['details']), ('Sam', 'Not appropriate for kids', 'Not appropriate'),
        )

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
        client_for(self.riley).post(f'/api/media/{self.media["id"]}/report/', {'reason': 'spam'}, format='json')
        self.assertTrue(Media.objects.get(pk=self.media['id']).hidden)
        [photo] = self.page()['photos']
        self.assertEqual([r['reason'] for r in photo['reports']], ['spam'])
        self.assertEqual(self.act('dance', expect=400)['error'], 'Choose show it again, keep it removed, or turn off their account.')


class ChatReportTestCase(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user('ann@everygamehq.com', None, first_name='Ann', is_moderator=True)
        self.coach = User.objects.create_user('pat@example.com', None, first_name='Pat', is_coach=True)
        self.mom = User.objects.create_user('sam@example.com', None, first_name='Sam', is_parent=True)
        self.dad = User.objects.create_user('dan@example.com', None, first_name='Dan', is_parent=True)
        self.kim = User.objects.create_user(None, None, first_name='Kim', type=User.Type.YOUTH)
        for parent in (self.mom, self.dad):
            Link.objects.create(manager=parent, member=self.kim, updated_at=timezone.now(), version=next_version())
        coach_team(self.coach, self.kim)
        self.chat = client_for(self.coach).get(f'/api/conversations/team/{Team.objects.get().id}/').data['conversation']['id']
        self.rude = self.say(self.coach, 'Something rude')

    def say(self, user, text):
        res = client_for(user).post(f'/api/conversations/{self.chat}/messages/', {'text': text}, format='json')
        self.assertEqual(res.status_code, 201, res.data)
        return res.data

    def report(self, user, expect=201, **data):
        res = client_for(user).post(f'/api/messages/{self.rude["id"]}/report/', data or {'reason': 'bullying'}, format='json')
        self.assertEqual(res.status_code, expect, res.data)
        return res.data

    def seen_by(self, user):
        messages = client_for(user).get(f'/api/conversations/{self.chat}/').data['messages']
        return next(m for m in messages if m['id'] == self.rude['id'])

    def act(self, action):
        res = client_for(self.staff).post(f'/api/staff/messages/{self.rude["id"]}/', {'action': action}, format='json')
        self.assertEqual(res.status_code, 200, res.data)
        return res.data


class MessageReportTests(ChatReportTestCase):
    def test_one_report_hides_it_from_who_reported_it_and_two_from_everyone(self):
        self.assertEqual(self.report(self.mom, 400, details='Mean')['error'], "Choose why you're reporting it.")
        self.assertTrue(self.report(self.mom)['youReported'])
        self.assertEqual((self.seen_by(self.mom)['youReported'], self.seen_by(self.dad)['text']), (True, 'Something rude'))
        self.report(self.dad, reason='safety', details='Scary')
        for user in (self.dad, self.coach):
            self.assertEqual((self.seen_by(user)['hidden'], self.seen_by(user)['text']), (True, ''))
        [waiting] = client_for(self.staff).get('/api/staff/reports/').data['messages']
        self.assertEqual(waiting['text'], 'Something rude')
        self.assertEqual(waiting['conversation']['title'], "Pat's team's team chat")
        self.assertEqual([r['reasonLabel'] for r in waiting['reports']], ['Bullying or harassment', "Threatens someone's safety"])

    def test_leaving_it_up_shows_it_again(self):
        self.report(self.mom)
        self.report(self.dad)
        page = self.act('keep')
        self.assertEqual((page['messages'], page['waiting']), ([], 0))
        self.assertEqual(self.seen_by(self.coach)['text'], 'Something rude')
        # They can report it again once it's been reviewed.
        self.report(self.mom)

    def test_staff_read_the_conversation_around_it_and_that_is_kept(self):
        self.say(self.mom, 'Excuse me?')
        self.report(self.mom)
        res = client_for(self.staff).get(f'/api/staff/messages/{self.rude["id"]}/context/').data
        self.assertEqual([m['text'] for m in res['messages']], ['Something rude', 'Excuse me?'])
        self.assertEqual(StaffAction.objects.get().action, 'view_conversation')
        self.assertEqual(client_for(self.mom).get(f'/api/staff/messages/{self.rude["id"]}/context/').status_code, 404)

    def test_stopping_someone_messaging(self):
        self.report(self.mom)
        page = self.act('ban')
        self.assertEqual([b['person']['firstName'] for b in page['bans']], ['Pat'])
        self.assertTrue(self.seen_by(self.mom)['removed'])
        # Pat can read but not post, start conversations, or be found.
        res = client_for(self.coach).post(f'/api/conversations/{self.chat}/messages/', {'text': 'Hi'}, format='json')
        self.assertEqual(res.status_code, 403)
        self.assertIn('stopped you from sending messages', res.data['error'])
        self.assertEqual(client_for(self.coach).post('/api/conversations/', {'userId': self.mom.id}, format='json').status_code, 403)
        self.assertEqual(client_for(self.coach).get(f'/api/conversations/{self.chat}/').status_code, 200)
        self.assertEqual(client_for(self.mom).get('/api/conversations/people/', {'q': 'pat'}).data['people'], [])
        # Letting them again.
        page = client_for(self.staff).delete(f'/api/staff/bans/{page["bans"][0]["id"]}/').data
        self.assertEqual(page['bans'], [])
        self.say(self.coach, 'Sorry')
        self.assertEqual([d['action'] for d in page['done']], ['lift_ban', 'ban', 'remove_message'])

    def test_turning_off_the_sender(self):
        self.report(self.mom)
        self.act('turnOff')
        self.coach.refresh_from_db()
        self.assertFalse(self.coach.is_active)


class WhoIsToldTests(ChatReportTestCase):
    def kinds(self, user):
        return list(Notification.objects.filter(user=user).values_list('kind', flat=True))

    def test_whoever_runs_the_team_hears_of_reports_in_its_chat_but_not_who_made_them(self):
        manager = User.objects.create_user('max@example.com', None, first_name='Max')
        TeamStaff.objects.create(team=Team.objects.get(), user=manager, role=TeamStaff.Role.MANAGER)
        self.report(self.mom)
        self.report(self.dad)
        # Pat sent it and Sam reported it, so only Max is told, once.
        self.assertEqual(self.kinds(manager), ['team_chat_reported'])
        self.assertEqual((self.kinds(self.coach), self.kinds(self.mom)), ([], []))
        note = client_for(manager).get('/api/notifications/').data['notifications'][0]
        self.assertEqual((note['chatMessage']['sender']['firstName'], note['chatMessage']['text']), ('Pat', ''))
        self.assertNotIn('Sam', str(note))

    def test_a_safety_report_is_pushed_to_staff(self):
        PushDevice.objects.create(user=self.staff, token='ExponentPushToken[ann]', platform='ios')
        push.outbox.clear()
        self.report(self.mom, reason='safety')
        self.assertEqual([p['body'] for p in push.outbox], ["Safety report: a message in Pat's team's chat. Open Reports to look at it."])

    def test_reporters_hear_it_was_looked_into_and_the_sender_hears_it_was_removed(self):
        self.report(self.mom)
        self.report(self.dad)
        self.act('remove')
        self.assertEqual((self.kinds(self.mom), self.kinds(self.dad)), (['report_reviewed'], ['report_reviewed']))
        self.assertEqual(self.kinds(self.coach), ['message_removed'])
        note = client_for(self.coach).get('/api/notifications/').data['notifications'][0]
        self.assertEqual(note['chatMessage']['text'], 'Something rude')

    def test_left_up_the_sender_hears_nothing(self):
        self.report(self.mom)
        self.act('keep')
        self.assertEqual((self.kinds(self.mom), self.kinds(self.coach)), (['report_reviewed'], []))


class TeamPhotoReportTests(GalleryTestCase):
    def test_whoever_runs_the_team_hears_of_a_reported_photo_on_its_page(self):
        staff = User.objects.create_user('ann@everygamehq.com', None, first_name='Ann', is_moderator=True)
        media = Media.objects.get(pk=self.upload(self.sam)['id'])
        TeamMedia.objects.create(team=Team.objects.get(), media=media, status=TeamMedia.Status.APPROVED)
        client_for(self.riley).post(f'/api/media/{media.id}/report/', {'reason': 'spam'}, format='json')
        self.assertEqual(list(Notification.objects.filter(user=self.coach).values_list('kind', flat=True)), ['team_media_reported'])
        client_for(staff).post(f'/api/staff/media/{media.id}/', {'action': 'keep'}, format='json')
        self.assertIn('media_removed', Notification.objects.filter(user=self.sam).values_list('kind', flat=True))
        self.assertEqual(list(Notification.objects.filter(user=self.riley).values_list('kind', flat=True)), ['report_reviewed'])


class PersonReportTests(ChatReportTestCase):
    def test_reporting_someone_from_a_conversation_between_the_two_of_you(self):
        stranger = User.objects.create_user('val@example.com', None, first_name='Val')
        start = client_for(stranger).post('/api/conversations/', {'userId': self.mom.id, 'text': 'Hey'}, format='json').data
        client_for(stranger).post(f'/api/conversations/{start["id"]}/messages/', {'text': 'Answer me'}, format='json')
        res = client_for(self.mom).post(f'/api/conversations/{start["id"]}/report/', {'reason': 'bullying', 'details': 'Keeps writing'}, format='json')
        self.assertEqual(res.status_code, 201, res.data)
        # Only for two people.
        res = client_for(self.mom).post(f'/api/conversations/{self.chat}/report/', {'reason': 'spam'}, format='json')
        self.assertEqual(res.status_code, 400)
        page = client_for(self.staff).get('/api/staff/reports/').data
        [reported] = page['people']
        self.assertEqual((reported['person']['firstName'], reported['report']['details']), ('Val', 'Keeps writing'))
        self.assertEqual([m['text'] for m in reported['messages']], ['Hey', 'Answer me'])
        self.assertEqual(page['waiting'], 1)
        page = client_for(self.staff).post(f'/api/staff/person-reports/{reported["id"]}/', {'action': 'ban'}, format='json').data
        self.assertEqual((page['people'], [b['person']['firstName'] for b in page['bans']]), ([], ['Val']))
        self.assertEqual(list(Notification.objects.filter(user=self.mom).values_list('kind', flat=True)), ['report_reviewed'])
        self.assertFalse(Notification.objects.filter(user=stranger).exists())


class AccountsPageTests(GalleryTestCase):
    def setUp(self):
        super().setUp()
        self.staff = User.objects.create_user('ann@everygamehq.com', None, first_name='Ann', is_moderator=True)

    def test_only_staff_find_and_see_accounts(self):
        for user in (self.alex, self.sam):
            self.assertEqual(client_for(user).get('/api/staff/accounts/?q=sam').status_code, 404)
            self.assertEqual(client_for(user).get(f'/api/staff/accounts/{self.kid.id}/').status_code, 404)

    def test_staff_find_accounts_by_name_email_username_or_id(self):
        def found(q):
            res = client_for(self.staff).get('/api/staff/accounts/', {'q': q})
            self.assertEqual(res.status_code, 200)
            return {a['id'] for a in res.data['accounts']}

        self.assertEqual(found('riley@'), {self.riley.id})
        self.assertEqual(found('kim'), {self.kid.id})
        self.assertIn(self.sam.id, found(str(self.sam.id)))
        self.assertEqual(found(''), set())

    def test_an_account_shows_its_family_teams_and_reports_and_looking_is_kept(self):
        media = self.upload(self.alex)
        client_for(self.sam).post(f'/api/media/{media["id"]}/report/', {'reason': 'spam'}, format='json')
        res = client_for(self.staff).get(f'/api/staff/accounts/{self.kid.id}/')
        self.assertEqual(res.status_code, 200)
        self.assertEqual([p['person']['id'] for p in res.data['family']['parents']], [self.sam.id])
        self.assertEqual(len(res.data['teams']['playing']), 1)
        self.assertTrue(res.data['state']['on'])

        alex = client_for(self.staff).get(f'/api/staff/accounts/{self.alex.id}/').data
        self.assertEqual([(r['about'], r['reason'], r['open']) for r in alex['reports']], [('photo', 'spam', True)])
        self.assertEqual(alex['photos']['uploaded'], 1)
        self.assertEqual(
            StaffAction.objects.filter(staff=self.staff, action=StaffAction.Action.VIEW_ACCOUNT).count(), 2,
        )

    def test_shows_who_turned_an_account_off(self):
        User.objects.filter(pk=self.alex.pk).update(is_active=False)
        self.assertEqual(client_for(self.staff).get(f'/api/staff/accounts/{self.alex.id}/').data['state']['by'], 'everygamehq')
