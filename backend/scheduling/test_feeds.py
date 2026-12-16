from datetime import date, datetime, time, timedelta
from datetime import timezone as dt_timezone
from zoneinfo import ZoneInfo

from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Link, User
from sync.models import next_version
from teams.models import Team, TeamEvent, TeamEventRsvp, TeamMember, TeamStaff

from .feeds import fold
from .models import CalendarFeed, CalendarFeedFetch, CoachEvent, CoachLocation, EventSignup


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def unfolded(text):
    """The feed's lines, with long ones put back together."""
    return text.replace('\r\n ', '').split('\r\n')


@override_settings(WEB_APP_URL='https://web.example.com')
class CalendarFeedTests(TestCase):
    def setUp(self):
        self.coach = User.objects.create_user('pat@example.com', None, first_name='Pat', last_name='Coach', is_coach=True)
        self.parent = User.objects.create_user('sam@example.com', None, first_name='Sam', is_parent=True)
        self.kim = User.objects.create_user(None, None, first_name='Kim', type=User.Type.YOUTH, birth_date=date(2015, 5, 1))
        for manager, role in ((self.parent, Link.Role.PARENT), (self.coach, Link.Role.COACH)):
            Link.objects.create(manager=manager, member=self.kim, role=role, updated_at=timezone.now(), version=next_version())
        self.team = Team.objects.create(name='Westside', timezone='America/Denver', created_by=self.coach)
        TeamStaff.objects.create(team=self.team, user=self.coach, role='head_coach')
        TeamMember.objects.create(team=self.team, player=self.kim)
        self.day = timezone.localdate() + timedelta(days=3)

    def link(self, user, person=None):
        res = client_for(user).get('/api/calendar-feed/' + (f'?person={person.id}' if person else ''))
        self.assertEqual(res.status_code, 200, res.data)
        return res.data['url']

    def feed(self, url, expect=200):
        res = self.client.get(url.removeprefix('http://testserver'))
        self.assertEqual(res.status_code, expect)
        return res.content.decode()

    def test_one_secret_link_each_until_a_new_one_is_made(self):
        url = self.link(self.parent)
        self.assertTrue(url.startswith('http://testserver/api/calendar/') and url.endswith('.ics'))
        self.assertEqual(self.link(self.parent), url)
        self.assertIsNone(client_for(self.parent).get('/api/calendar-feed/').data['lastFetched'])
        self.assertIn('BEGIN:VCALENDAR', self.feed(url))
        self.assertIsNotNone(client_for(self.parent).get('/api/calendar-feed/').data['lastFetched'])
        new = client_for(self.parent).post('/api/calendar-feed/', {}, format='json').data['url']
        self.assertNotEqual(new, url)
        self.assertIn('was replaced', self.feed(url, expect=404))
        self.feed(new)

    def test_each_fetch_is_kept_for_30_days_and_the_page_shows_each_apps_last(self):
        url = self.link(self.parent).removeprefix('http://testserver')
        TeamEvent.objects.create(team=self.team, kind='practice', date=self.day, start=600, end=660)
        google = 'Google-Calendar-Importer'
        apple = 'iOS/18.1 (22B83) dataaccessd/1.0'
        self.client.get(url, HTTP_USER_AGENT=google, HTTP_X_FORWARDED_FOR='203.0.113.9, 10.0.0.1')
        self.client.get(url, HTTP_USER_AGENT=apple)
        fetch = CalendarFeedFetch.objects.get(app='google')
        self.assertEqual((fetch.user, fetch.found, fetch.ip, fetch.user_agent), (self.parent, True, '203.0.113.9', google))
        self.assertEqual(fetch.events, 1)
        apps = client_for(self.parent).get('/api/calendar-feed/').data['apps']
        self.assertEqual([a['app'] for a in apps], ['apple', 'google'])
        # A replaced link's fetches are kept, but aren't who checks the new one.
        client_for(self.parent).post('/api/calendar-feed/', {}, format='json')
        self.assertEqual(client_for(self.parent).get('/api/calendar-feed/').data['apps'], [])
        self.client.get(url, HTTP_USER_AGENT='Microsoft Office/16.0 (Outlook)')
        failed = CalendarFeedFetch.objects.get(found=False)
        self.assertEqual((failed.user, failed.app, failed.events, failed.token_start), (None, 'outlook', None, url.split('/')[-1][:8]))
        # Ones older than 30 days go.
        CalendarFeedFetch.objects.filter(app='google').update(fetched_at=timezone.now() - timedelta(days=31))
        self.client.get(url)
        self.assertFalse(CalendarFeedFetch.objects.filter(app='google').exists())
        self.assertEqual(CalendarFeedFetch.objects.count(), 3)

    def test_parents_get_their_childs_link_and_nobody_else_does(self):
        kims = self.link(self.parent, self.kim)
        self.assertEqual(self.link(self.kim), kims)
        self.assertIn('X-WR-CALNAME:EveryGameHQ: Kim', self.feed(kims))
        # Not even their coach, since it says where a child will be.
        self.assertEqual(client_for(self.coach).get(f'/api/calendar-feed/?person={self.kim.id}').status_code, 403)
        self.assertEqual(client_for(self.parent).get('/api/calendar-feed/?person=nope').status_code, 403)

    def test_what_a_family_sees(self):
        practice = TeamEvent.objects.create(team=self.team, kind='practice', date=self.day, start=17 * 60, end=18 * 60 + 30)
        game = TeamEvent.objects.create(
            team=self.team, kind='game', opponent='Lincoln', home_away='away', date=self.day, start=10 * 60, end=11 * 60,
            arrive=9 * 60 + 30, location_name='Lincoln Gym', address='1 Main St, Denver', timezone='America/Chicago',
        )
        TeamEvent.objects.create(team=self.team, kind='practice', date=self.day + timedelta(days=1), start=600, end=660, canceled=True)
        TeamEvent.objects.create(team=self.team, kind='practice', date=self.day + timedelta(days=400), start=600, end=660)
        TeamEventRsvp.objects.create(event=game, player=self.kim, answer='going')
        place = CoachLocation.objects.create(coach=self.coach, name='Roxbury Park')
        clinic = CoachEvent.objects.create(coach=self.coach, title='Skills Clinic', date=self.day, start=840, end=960, location=place)
        EventSignup.objects.create(event=clinic, person=self.kim, signed_up_by=self.parent)

        lines = unfolded(self.feed(self.link(self.parent)))
        summaries = [l for l in lines if l.startswith('SUMMARY:')]
        # Soonest first, named for the child, with canceled ones kept and nothing more than a year ahead.
        self.assertEqual(summaries, [
            'SUMMARY:Kim: Game vs. Lincoln (away) (Westside)',
            'SUMMARY:Kim: Skills Clinic',
            'SUMMARY:Kim: Practice (Westside)',
            'SUMMARY:Canceled: Kim: Practice (Westside)',
        ])
        self.assertIn('STATUS:CANCELLED', lines)
        # The game is in Chicago; practice follows the team, in Denver. Both are sent in UTC.
        self.assertIn(f'DTSTART:{self.utc(10 * 60, "America/Chicago")}', lines)
        self.assertIn(f'DTSTART:{self.utc(17 * 60, "America/Denver")}', lines)
        self.assertIn(f'UID:team-event-{practice.id}@everygamehq.com', lines)
        self.assertIn('LOCATION:Lincoln Gym\\, 1 Main St\\, Denver', lines)
        game_description = next(l for l in lines if l.startswith('DESCRIPTION:Arrive'))
        self.assertEqual(game_description, f'DESCRIPTION:Arrive by 9:30 AM\\nKim: Going\\nhttps://web.example.com/team-event/{game.id}')
        self.assertIn(f'DESCRIPTION:Coach Pat Coach\\nGoing: Kim\\nhttps://web.example.com/events/{clinic.id}', lines)

    def utc(self, minutes, zone):
        local = datetime.combine(self.day, time(minutes // 60, minutes % 60), tzinfo=ZoneInfo(zone))
        return local.astimezone(dt_timezone.utc).strftime('%Y%m%dT%H%M%SZ')

    def test_what_a_coach_sees(self):
        TeamEvent.objects.create(team=self.team, kind='practice', date=self.day, start=17 * 60, end=18 * 60)
        event = self.team.events.get()
        TeamEventRsvp.objects.create(event=event, player=self.kim, answer='maybe')
        place = CoachLocation.objects.create(coach=self.coach, name='Roxbury Park')
        clinic = CoachEvent.objects.create(coach=self.coach, title='Skills Clinic', date=self.day, start=840, end=960, location=place, capacity=12)
        EventSignup.objects.create(event=clinic, person=self.kim, signed_up_by=self.parent)
        lines = unfolded(self.feed(self.link(self.coach)))
        self.assertIn('SUMMARY:Skills Clinic', lines)
        self.assertIn('SUMMARY:Practice (Westside)', lines)
        self.assertIn(f'DESCRIPTION:1 signed up\\, 11 spots left\\nhttps://web.example.com/events/{clinic.id}', lines)
        self.assertIn(f'DESCRIPTION:0 going · 1 maybe · 0 can\'t go\\nhttps://web.example.com/team-event/{event.id}', lines)

    def test_events_that_end_on_a_later_date(self):
        # 11 PM to 1 AM, in the team's time zone.
        TeamEvent.objects.create(team=self.team, kind='other', title='Lock-in', date=self.day, start=23 * 60, end=25 * 60)
        lines = unfolded(self.feed(self.link(self.coach)))
        ends = datetime.combine(self.day + timedelta(days=1), time(1), tzinfo=ZoneInfo(self.team.timezone))
        self.assertIn(f'DTEND:{ends.astimezone(dt_timezone.utc).strftime("%Y%m%dT%H%M%SZ")}', lines)

    def test_sport_emoji_before_titles_when_chosen(self):
        TeamEvent.objects.create(team=self.team, kind='practice', date=self.day, start=17 * 60, end=18 * 60)
        soccer = Team.objects.create(name='United', sport='soccer', created_by=self.coach)
        TeamStaff.objects.create(team=soccer, user=self.coach, role='head_coach')
        TeamEvent.objects.create(team=soccer, kind='practice', date=self.day, start=19 * 60, end=20 * 60)
        place = CoachLocation.objects.create(coach=self.coach, name='Roxbury Park')
        CoachEvent.objects.create(coach=self.coach, title='Skills Clinic', date=self.day, start=840, end=960, location=place)
        url = self.link(self.coach)
        self.assertFalse(client_for(self.coach).get('/api/calendar-feed/').data['sportEmoji'])

        res = client_for(self.coach).patch('/api/calendar-feed/', {'sportEmoji': True}, format='json')
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual((res.data['url'], res.data['sportEmoji']), (url, True))
        summaries = [l for l in unfolded(self.feed(url)) if l.startswith('SUMMARY:')]
        # Each event gets its own sport's: the location's for the clinic, the team's for practices.
        self.assertEqual(summaries, ['SUMMARY:🏀 Skills Clinic', 'SUMMARY:🏀 Practice (Westside)', 'SUMMARY:⚽ Practice (United)'])

        # A new link keeps the choice.
        new = client_for(self.coach).post('/api/calendar-feed/', {}, format='json').data
        self.assertTrue(new['sportEmoji'])
        self.assertEqual(client_for(self.coach).patch('/api/calendar-feed/', {'sportEmoji': 'yes'}, format='json').status_code, 400)
        client_for(self.coach).patch('/api/calendar-feed/', {'sportEmoji': False}, format='json')
        self.assertIn('SUMMARY:Skills Clinic', unfolded(self.feed(new['url'])))

    def test_removing_a_parent_replaces_the_childs_link(self):
        kims = self.link(self.parent, self.kim)
        link = Link.objects.get(manager=self.parent, member=self.kim)
        res = client_for(self.parent).post(
            '/api/sync/', {'cursor': 0, 'changes': {'links': [{'id': link.id, 'deleted': True, 'updatedAt': 9e12}]}}, format='json'
        )
        self.assertEqual(res.status_code, 200, res.data)
        self.feed(kims, expect=404)
        self.assertFalse(CalendarFeed.objects.filter(user=self.kim).exists())

    def test_long_lines_are_folded(self):
        line = 'DESCRIPTION:' + 'é' * 100
        folded = fold(line).split('\r\n')
        self.assertTrue(all(len(part.encode()) <= 75 for part in folded))
        self.assertEqual(''.join(p.removeprefix(' ') for p in folded), line)
