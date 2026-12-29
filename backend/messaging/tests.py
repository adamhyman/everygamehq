from django.core import mail
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts import push
from accounts.deletion import delete_account
from accounts.models import Link, PendingDelivery, PushDevice, User
from accounts.test_coaching import coach_team
from leagues.models import League
from organizations.models import Organization, OrganizationStaff
from sync.models import next_version
from teams.models import Team, TeamMember, TeamStaff

from .models import Conversation, Message, Report


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def link(parent, child):
    Link.objects.create(manager=parent, member=child, updated_at=timezone.now(), version=next_version())


@override_settings(WEB_APP_URL='https://web.example.com')
class MessagingTests(TestCase):
    def setUp(self):
        self.coach = User.objects.create_user('pat@example.com', None, first_name='Pat', last_name='Lee', is_coach=True)
        self.mom = User.objects.create_user('sam@example.com', None, first_name='Sam', last_name='Kay', is_parent=True, email_verified=True)
        self.dad = User.objects.create_user('dan@example.com', None, first_name='Dan', last_name='Kay', is_parent=True)
        self.kim = User.objects.create_user(None, None, first_name='Kim', last_name='Kay', type=User.Type.YOUTH)
        self.ash = User.objects.create_user('ash@example.com', None, first_name='Ash', last_name='Moe', is_player=True)
        self.stranger = User.objects.create_user('val@example.com', None, first_name='Val', last_name='Ng', is_parent=True)
        link(self.mom, self.kim)
        link(self.dad, self.kim)
        self.team = coach_team(self.coach, self.kim, self.ash)
        push.outbox.clear()

    def post(self, user, url, data=None, expect=201):
        with self.captureOnCommitCallbacks(execute=True):
            res = client_for(user).post(url, data or {}, format='json')
        self.assertEqual(res.status_code, expect, getattr(res, 'data', None))
        return res.data

    def start(self, user, expect=201, **data):
        return self.post(user, '/api/conversations/', data, expect)

    def say(self, user, conversation_id, text, expect=201):
        return self.post(user, f'/api/conversations/{conversation_id}/messages/', {'text': text}, expect)

    def chat(self, user, expect=200):
        res = client_for(user).get(f'/api/conversations/team/{self.team.id}/')
        self.assertEqual(res.status_code, expect, getattr(res, 'data', None))
        return res.data

    def unread(self, user):
        return client_for(user).get('/api/conversations/unread/').data['unread']

    def test_anyone_can_message_any_adult_and_has_one_conversation_with_them(self):
        started = self.start(self.stranger, userId=self.coach.id, text='Do you have room on your team?')
        self.assertEqual((started['kind'], started['title']), ('direct', 'Pat Lee'))
        again = self.start(self.coach, userId=self.stranger.id)
        self.assertEqual(again['id'], started['id'])
        self.assertEqual(again['title'], 'Val Ng')
        self.assertEqual(again['unread'], 1)
        self.assertEqual(again['lastMessage']['text'], 'Do you have room on your team?')

    def test_youth_are_never_in_messages(self):
        self.assertIn('only between adults', self.start(self.coach, 400, userId=self.kim.id)['error'])
        self.assertEqual(client_for(self.kim).get('/api/conversations/').status_code, 403)
        self.assertEqual(self.unread(self.kim), 0)
        members = [m['user']['firstName'] for m in self.chat(self.coach)['conversation']['members']]
        # Coaches first, then players and families.
        self.assertEqual(members, ['Pat', 'Ash', 'Dan', 'Sam'])
        self.chat(self.kim, expect=403)

    def test_someone_blocked_cant_start_or_send_one_to_one(self):
        convo = self.start(self.stranger, userId=self.mom.id, text='Hi')
        self.post(self.mom, '/api/message-blocks/', {'userId': self.stranger.id}, expect=200)
        self.assertEqual(self.say(self.stranger, convo['id'], 'Hello?', expect=403)['error'], "You can't message Sam Kay.")
        self.assertEqual(self.start(self.stranger, 400, userIds=[self.mom.id, self.coach.id])['error'], "You can't message Sam Kay.")
        # She can still write to him, and unblock him.
        self.say(self.mom, convo['id'], 'Please stop.')
        client_for(self.mom).delete(f'/api/message-blocks/{self.stranger.id}/')
        self.say(self.stranger, convo['id'], 'Sorry.')

    def test_a_coach_messages_all_of_a_childs_parents_as_a_group(self):
        group = self.start(self.coach, playerId=self.kim.id, text='Kim did great today.')
        self.assertEqual((group['kind'], group['title']), ('group', "Kim Kay's parents and guardians"))
        self.assertEqual([m['user']['firstName'] for m in group['members']], ['Dan', 'Pat', 'Sam'])
        # Starting it again opens the same one.
        self.assertEqual(self.start(self.coach, playerId=self.kim.id)['id'], group['id'])
        # A guardian added later isn't in it.
        gran = User.objects.create_user('gran@example.com', None, first_name='Gran', is_parent=True)
        link(gran, self.kim)
        self.assertNotIn(gran.id, [m['user']['id'] for m in client_for(self.coach).get(f'/api/conversations/{group["id"]}/').data['conversation']['members']])
        # Someone who doesn't know Kim can't.
        self.assertEqual(self.start(self.stranger, 400, playerId=self.kim.id)['error'], 'No such player.')

    def test_groups_can_be_left_renamed_and_added_to(self):
        group = self.start(self.mom, userIds=[self.dad.id, self.ash.id], name='Carpool')
        self.assertEqual(group['title'], 'Carpool')
        self.post(self.ash, f'/api/conversations/{group["id"]}/leave/', expect=204)
        self.assertEqual(client_for(self.ash).get(f'/api/conversations/{group["id"]}/').status_code, 404)
        self.post(self.dad, f'/api/conversations/{group["id"]}/members/', {'userIds': [self.ash.id]}, expect=200)
        self.assertEqual(client_for(self.ash).get(f'/api/conversations/{group["id"]}/').status_code, 200)
        res = client_for(self.dad).patch(f'/api/conversations/{group["id"]}/', {'name': 'Rides'}, format='json')
        self.assertEqual(res.data['title'], 'Rides')

    def test_a_team_chat_comes_and_goes_with_the_roster(self):
        listed = client_for(self.mom).get('/api/conversations/').data['conversations']
        self.assertEqual([(c['kind'], c['title']) for c in listed], [('team', "Pat's team")])
        TeamMember.objects.filter(player=self.kim).update(left_at=timezone.now())
        self.assertEqual(client_for(self.mom).get('/api/conversations/').data['conversations'], [])
        self.chat(self.mom, expect=404)

    def test_only_coaches_post_when_the_coach_says_so(self):
        convo = self.chat(self.coach)['conversation']
        self.say(self.mom, convo['id'], 'Who has the snack schedule?')
        res = client_for(self.mom).patch(f'/api/conversations/{convo["id"]}/', {'coachesOnly': True}, format='json')
        self.assertEqual(res.status_code, 403)
        client_for(self.coach).patch(f'/api/conversations/{convo["id"]}/', {'coachesOnly': True}, format='json')
        self.assertEqual(self.say(self.mom, convo['id'], 'Hello?', expect=403)['error'], "Only Pat's team's coaches can post in its chat right now.")
        self.say(self.coach, convo['id'], 'Practice at 5.')
        self.team.archived_at = timezone.now()
        self.team.save()
        self.assertIn('archived', self.say(self.coach, convo['id'], 'One more', expect=403)['error'])

    def test_organization_admins_read_and_post_in_their_teams_chats(self):
        org = Organization.objects.create(name='Hoops Club')
        admin = User.objects.create_user('ann@example.com', None, first_name='Ann', is_coach=True)
        OrganizationStaff.objects.create(organization=org, user=admin, role=OrganizationStaff.Role.ADMIN)
        self.team.organization = org
        self.team.save()
        convo = self.chat(self.coach)['conversation']
        self.say(self.coach, convo['id'], 'Hi all')
        # It isn't in her list until she opens it, and she isn't told about it until then.
        self.assertEqual(client_for(admin).get('/api/conversations/').data['conversations'], [])
        self.assertEqual([p['to'] for p in push.outbox if 'Ann' in p['body']], [])
        roles = {m['user']['firstName']: m['role'] for m in self.chat(admin)['conversation']['members']}
        self.assertEqual(roles, {'Ann': 'admin', 'Ash': 'player', 'Dan': 'family', 'Pat': 'coach', 'Sam': 'family'})
        self.say(admin, convo['id'], 'Welcome to the club!')
        self.assertEqual(len(client_for(admin).get('/api/conversations/').data['conversations']), 1)
        self.assertEqual(self.stranger_cant_see(convo['id']), 404)

    def stranger_cant_see(self, conversation_id):
        return client_for(self.stranger).get(f'/api/conversations/{conversation_id}/').status_code

    def test_unread_and_reading(self):
        convo = self.chat(self.coach)['conversation']
        first = self.say(self.coach, convo['id'], 'Practice at 5.')
        self.say(self.coach, convo['id'], 'Bring water.')
        self.assertEqual((self.unread(self.mom), self.unread(self.coach)), (2, 0))
        self.post(self.mom, f'/api/conversations/{convo["id"]}/read/', {'messageId': first['id']}, expect=200)
        self.assertEqual(self.unread(self.mom), 1)
        # Polling for what's new.
        res = client_for(self.mom).get(f'/api/conversations/{convo["id"]}/', {'after': first['id']}).data
        self.assertEqual([m['text'] for m in res['messages']], ['Bring water.'])
        lastread = {m['user']['firstName']: m['lastRead'] for m in res['conversation']['members']}
        self.assertEqual((lastread['Sam'], lastread['Dan']), (first['id'], 0))

    def test_new_messages_are_pushed_and_emailed_once_until_read(self):
        PushDevice.objects.create(user=self.mom, token='ExponentPushToken[sam]', platform='ios')
        PushDevice.objects.create(user=self.coach, token='ExponentPushToken[pat]', platform='ios')
        self.mom.notification_settings = {'email': {'messages': 'now'}}
        self.mom.save()
        convo = self.start(self.coach, userId=self.mom.id)
        self.say(self.coach, convo['id'], 'Can Kim play Saturday?')
        second = self.say(self.coach, convo['id'], 'Game is at 9.')
        self.assertEqual([p['body'] for p in push.outbox], ['Pat Lee: Can Kim play Saturday?', 'Pat Lee: Game is at 9.'])
        [email] = mail.outbox
        self.assertEqual(email.subject, 'Pat Lee sent you a message')
        self.assertIn('"Can Kim play Saturday?"', email.body)
        self.assertIn(f'Reply on EveryGameHQ: https://web.example.com/messages/{convo["id"]}', email.body)
        # Once she's read them, the next one is emailed too.
        self.post(self.mom, f'/api/conversations/{convo["id"]}/read/', {'messageId': second['id']}, expect=200)
        self.say(self.coach, convo['id'], 'Thanks!')
        self.assertEqual(len(mail.outbox), 2)
        # Muted, nothing comes.
        client_for(self.mom).patch(f'/api/conversations/{convo["id"]}/', {'muted': True}, format='json')
        push.outbox.clear()
        self.say(self.coach, convo['id'], 'Hello?')
        self.assertEqual((push.outbox, len(mail.outbox)), ([], 2))

    def test_a_conversation_is_one_line_in_the_daily_summary(self):
        convo = self.chat(self.coach)['conversation']
        self.say(self.coach, convo['id'], 'Practice at 5.')
        self.say(self.coach, convo['id'], 'Bring water.')
        [line] = PendingDelivery.objects.filter(user=self.mom, category='messages')
        self.assertEqual(line.body, "New messages in Pat's team")

    def test_removing_and_reporting_messages(self):
        convo = self.chat(self.coach)['conversation']
        rude = self.say(self.mom, convo['id'], 'Something rude')
        self.assertEqual(client_for(self.dad).delete(f'/api/messages/{rude["id"]}/').status_code, 403)
        self.post(self.dad, f'/api/messages/{rude["id"]}/report/', {'reason': 'Rude'})
        self.assertEqual(Report.objects.get().message_id, rude['id'])
        res = client_for(self.coach).delete(f'/api/messages/{rude["id"]}/').data
        self.assertEqual((res['removed'], res['text']), (True, ''))
        # What it said is kept.
        self.assertEqual(Message.objects.get(pk=rude['id']).text, 'Something rude')

    def test_messages_stay_when_their_sender_is_deleted(self):
        convo = self.start(self.stranger, userId=self.coach.id, text='Hi coach')
        delete_account(self.stranger)
        res = client_for(self.coach).get(f'/api/conversations/{convo["id"]}/').data
        self.assertEqual((res['messages'][0]['text'], res['messages'][0]['sender']), ('Hi coach', None))
        self.assertFalse(res['conversation']['canPost'])

    def test_finding_people_to_message(self):
        found = client_for(self.stranger).get('/api/conversations/people/', {'q': 'pat l'}).data['people']
        self.assertEqual([p['user']['firstName'] for p in found], ['Pat'])
        self.assertEqual(client_for(self.stranger).get('/api/conversations/people/', {'q': 'kim'}).data['people'], [])
        known = client_for(self.coach).get('/api/conversations/people/').data
        self.assertEqual(
            [(p['user']['firstName'], p['about']) for p in known['people']],
            [('Ash', ["Player, Pat's team"]), ('Dan', ["Parent or guardian, Pat's team"]), ('Sam', ["Parent or guardian, Pat's team"])],
        )
        self.assertEqual(
            [(f['player']['firstName'], [g['firstName'] for g in f['guardians']]) for f in known['families']],
            [('Kim', ['Dan', 'Sam'])],
        )
        self.assertEqual(Conversation.objects.count(), 0)

    def test_team_chat_members_say_who_they_are_on_the_team(self):
        lee = User.objects.create_user(None, None, first_name='Lee', type=User.Type.YOUTH)
        link(self.mom, lee)
        TeamMember.objects.create(team=self.team, player=lee)
        TeamStaff.objects.create(team=self.team, user=self.dad, role=TeamStaff.Role.ASSISTANT)
        members = self.chat(self.ash)['conversation']['members']
        self.assertEqual(
            [(m['user']['firstName'], m['roleLabel']) for m in members],
            [
                ('Dan', "Assistant coach · Kim's parent or guardian"), ('Pat', 'Head coach'), ('Ash', 'Player'),
                ('Sam', "Kim and Lee's parent or guardian"),
            ],
        )

    def test_the_team_page_says_how_many_chat_messages_are_waiting(self):
        team = client_for(self.mom).get(f'/api/teams/{self.team.id}/').data
        self.assertEqual((team['inChat'], team['chatUnread']), (True, 0))
        convo = self.chat(self.coach)['conversation']
        self.say(self.coach, convo['id'], 'Practice at 5.')
        self.assertEqual(client_for(self.mom).get(f'/api/teams/{self.team.id}/').data['chatUnread'], 1)
        self.assertEqual(client_for(self.coach).get(f'/api/teams/{self.team.id}/').data['chatUnread'], 0)

    def test_a_league_teams_chat_opens_when_its_teams_are_announced(self):
        org = Organization.objects.create(name='Westside Hoops')
        league = League.objects.create(organization=org, name='Westside Hoops', slug='westside')
        admin = User.objects.create_user('ann@example.com', None, first_name='Ann', is_coach=True)
        OrganizationStaff.objects.create(organization=org, user=admin, role=OrganizationStaff.Role.ADMIN)
        team = Team.objects.create(name='Hawks', league=league)
        TeamStaff.objects.create(team=team, user=self.stranger, role=TeamStaff.Role.HEAD_COACH)
        TeamMember.objects.create(team=team, player=self.kim)
        for user in (self.stranger, self.mom, admin):
            self.assertEqual(client_for(user).get(f'/api/conversations/team/{team.id}/').status_code, 404)
        self.assertNotIn('Hawks', [c['title'] for c in client_for(self.mom).get('/api/conversations/').data['conversations']])
        team.announced_at = timezone.now()
        team.save()
        self.assertIn('Hawks', [c['title'] for c in client_for(self.mom).get('/api/conversations/').data['conversations']])
        res = client_for(admin).get(f'/api/conversations/team/{team.id}/').data
        self.assertTrue(res['conversation']['runsChat'])
        # The league's own admins too.
        lou = User.objects.create_user('lou@example.com', None, first_name='Lou')
        league.admins.add(lou)
        res = client_for(lou).get(f'/api/conversations/team/{team.id}/').data
        self.assertTrue(res['conversation']['runsChat'])
        labels = {m['user']['firstName']: m['roleLabel'] for m in res['conversation']['members']}
        self.assertEqual((labels['Ann'], labels['Lou']), ('Organization admin', 'League admin'))
