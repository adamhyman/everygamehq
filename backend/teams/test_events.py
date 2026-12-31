from datetime import date, timedelta

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Link, Notification, User
from scheduling.models import CoachLocation
from sync.models import next_version

from .models import Team, TeamEvent, TeamMember, TeamStaff


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def link(manager, member):
    Link.objects.create(manager=manager, member=member, updated_at=timezone.now(), version=next_version())


class TeamEventTests(TestCase):
    def setUp(self):
        self.coach = User.objects.create_user('pat@example.com', None, first_name='Pat', is_coach=True)
        self.manager = User.objects.create_user('mo@example.com', None, first_name='Mo', is_parent=True)
        self.parent = User.objects.create_user('sam@example.com', None, first_name='Sam', is_parent=True)
        self.adult = User.objects.create_user('ash@example.com', None, first_name='Ash', is_player=True)
        self.stranger = User.objects.create_user('st@example.com', None, first_name='St', is_parent=True)
        self.kim = User.objects.create_user(None, None, first_name='Kim', type=User.Type.YOUTH, birth_date=date(2015, 5, 1))
        link(self.parent, self.kim)
        self.team = Team.objects.create(name='Westside Travel', created_by=self.coach)
        TeamStaff.objects.create(team=self.team, user=self.coach, role='head_coach')
        TeamStaff.objects.create(team=self.team, user=self.manager, role='manager')
        for player in (self.kim, self.adult):
            TeamMember.objects.create(team=self.team, player=player)
        self.day = timezone.localdate() + timedelta(days=3)

    def add(self, user=None, expect=201, **fields):
        body = {'kind': 'practice', 'date': self.day.isoformat(), 'start': 17 * 60, 'end': 18 * 60 + 30,
                'locationName': 'Lincoln Gym'} | fields
        res = client_for(user or self.coach).post(f'/api/teams/{self.team.id}/events/', body, format='json')
        self.assertEqual(res.status_code, expect, res.data)
        return res.data

    def kinds(self, user):
        return [n['kind'] for n in client_for(user).get('/api/notifications/').data['notifications']]

    def test_coaches_and_the_manager_keep_the_schedule(self):
        schedule = self.add()
        self.assertEqual([(e['kind'], e['locationName']) for e in schedule['events']], [('practice', 'Lincoln Gym')])
        self.add(self.manager, kind='game', opponent='Lincoln', homeAway='away', arrive=16 * 60 + 30)
        self.add(self.parent, expect=403)
        self.assertEqual(client_for(self.stranger).get(f'/api/teams/{self.team.id}/events/').status_code, 404)
        # Everyone on the team is told, except whoever added it.
        self.assertEqual(self.kinds(self.parent), ['team_event_added', 'team_event_added'])
        self.assertEqual(self.kinds(self.adult), ['team_event_added', 'team_event_added'])
        self.assertEqual(self.kinds(self.coach), ['team_event_added'])

    def test_places_to_choose_from(self):
        CoachLocation.objects.create(coach=self.coach, name='Roxbury Park', address='471 S Roxbury Dr')
        CoachLocation.objects.create(coach=self.coach, name='Old Gym', archived=True)
        # Not for this basketball team, unless basketball is one of its sports.
        CoachLocation.objects.create(coach=self.coach, name='Field 3', sports=['soccer'])
        CoachLocation.objects.create(coach=self.coach, name='Community Center', address='5 Elm St', sports=['soccer', 'basketball'])
        self.add(address='1 Main St')
        schedule = self.add(locationName='lincoln gym', address='1 MAIN ST')
        self.assertEqual(schedule['places'], [
            {'name': 'Community Center', 'address': '5 Elm St'},
            {'name': 'Lincoln Gym', 'address': '1 Main St'},
            {'name': 'Roxbury Park', 'address': '471 S Roxbury Dr'},
        ])
        # Only whoever keeps the schedule gets them.
        self.assertNotIn('places', client_for(self.parent).get(f'/api/teams/{self.team.id}/events/').data)

    def test_a_coach_can_save_the_place_to_their_locations(self):
        mine = lambda: list(CoachLocation.objects.filter(coach=self.coach).values_list('name', 'address', 'sports'))
        schedule = self.add(address='1 Main St')
        self.assertTrue(schedule['savesPlaces'])
        self.assertEqual(mine(), [])
        self.add(address='1 Main St', saveLocation=True)
        self.assertEqual(mine(), [('Lincoln Gym', '1 Main St', ['basketball'])])
        # Not twice.
        self.add(locationName='lincoln gym', address='1 MAIN ST', saveLocation=True)
        self.assertEqual(len(mine()), 1)
        self.assertIn("place's name", self.add(expect=400, locationName='', saveLocation=True)['error'])
        # Changing an event can save its new place too.
        event = schedule['events'][0]
        body = {k: event[k] for k in ('kind', 'date', 'start', 'end')} | {'locationName': 'Roxbury Park', 'saveLocation': True}
        res = client_for(self.coach).put(f'/api/team-events/{event["id"]}/', body, format='json')
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(len(mine()), 2)
        # A manager who isn't a coach has no locations to save to.
        self.assertFalse(self.add(self.manager, saveLocation=True)['savesPlaces'])
        self.assertFalse(CoachLocation.objects.filter(coach=self.manager).exists())

    def test_the_rules(self):
        self.assertIn('end after it starts', self.add(expect=400, end=16 * 60)['error'])
        self.assertIn('at or before the start', self.add(expect=400, arrive=17 * 60 + 15)['error'])
        self.assertIn('Enter a title', self.add(expect=400, kind='other')['error'])
        # Opponents are only for games.
        self.assertEqual(self.add(opponent='Lincoln')['events'][0]['opponent'], '')

    def test_weekly_practices(self):
        until = (self.day + timedelta(weeks=3)).isoformat()
        schedule = self.add(repeat={'every': 'week', 'until': until})
        self.assertEqual(len(schedule['events']), 4)
        series = schedule['events'][0]['series']
        self.assertEqual((series['every'], series['weekdays'], series['until']), ('week', [self.day.weekday()], until))
        self.assertTrue(all(e['series']['id'] == series['id'] for e in schedule['events']))
        # One notification for the whole series.
        note = client_for(self.parent).get('/api/notifications/').data['notifications'][0]
        self.assertEqual((note['kind'], note['teamEvent']['series']['id']), ('team_event_added', series['id']))
        self.assertIn('a year at most', self.add(expect=400, repeat={'every': 'week', 'until': (self.day + timedelta(weeks=60)).isoformat()})['error'])

    def test_repeating_every_day_or_on_some_weekdays(self):
        # Every day for a week: 8 dates.
        week = (self.day + timedelta(days=7)).isoformat()
        self.assertEqual(len(self.add(repeat={'every': 'day', 'until': week})['events']), 8)
        # Two weekdays a week for 2 weeks, always including the first date's.
        other = (self.day.weekday() + 2) % 7
        events = self.add(kind='game', repeat={'every': 'week', 'weekdays': [other], 'until': (self.day + timedelta(days=13)).isoformat()})['events']
        games = [date.fromisoformat(e['date']) for e in events if e['kind'] == 'game']
        self.assertEqual(sorted({d.weekday() for d in games}), sorted({self.day.weekday(), other}))
        self.assertEqual(len(games), 4)
        # It can't run into the next time.
        self.assertIn('run into the next', self.add(expect=400, end=17 * 60 + 1440 + 15, repeat={'every': 'day', 'until': week})['error'])
        self.assertIn('every day or every week', self.add(expect=400, repeat={'every': 'month', 'until': week})['error'])
        self.assertIn('after the first', self.add(expect=400, repeat={'every': 'day', 'until': self.day.isoformat()})['error'])

    def weekly(self, weeks=3, **fields):
        """Adds a practice every week for weeks more weeks, and returns its events, soonest first."""
        schedule = self.add(repeat={'every': 'week', 'until': (self.day + timedelta(weeks=weeks)).isoformat()}, **fields)
        return [e for e in schedule['events'] if e['series']]

    def change(self, event, apply, expect=200, **fields):
        body = {k: event[k] for k in ('kind', 'title', 'date', 'start', 'end', 'locationName')} | fields | {'apply': apply}
        res = client_for(self.coach).put(f'/api/team-events/{event["id"]}/', body, format='json')
        self.assertEqual(res.status_code, expect, res.data)
        return res.data

    def test_changing_a_series(self):
        events = self.weekly()
        # Just one: the others stay as they were.
        self.change(events[1], 'one', start=16 * 60)
        self.assertEqual([e.start for e in TeamEvent.objects.order_by('date')], [17 * 60, 16 * 60, 17 * 60, 17 * 60])
        # All of them, a day later: every date moves, and so do the series' weekday and end. The team is told once.
        Notification.objects.all().delete()
        data = self.change(events[0], 'all', start=18 * 60, end=19 * 60, date=(self.day + timedelta(days=1)).isoformat())
        found = list(TeamEvent.objects.order_by('date'))
        self.assertEqual([(e.date, e.start) for e in found], [(self.day + timedelta(weeks=w, days=1), 18 * 60) for w in range(4)])
        series = data['events'][0]['series']
        self.assertEqual((series['weekdays'], series['until']), ([(self.day.weekday() + 1) % 7], (self.day + timedelta(weeks=3, days=1)).isoformat()))
        note = client_for(self.parent).get('/api/notifications/').data['notifications']
        self.assertEqual([(n['kind'], n['series']['id']) for n in note], [('team_event_changed', series['id'])])
        # From the third on: those two become a series of their own, and the first two keep theirs, now ending sooner.
        self.change(data['events'][2], 'following', title='Late practice', start=20 * 60, end=21 * 60)
        found = list(TeamEvent.objects.order_by('date'))
        self.assertEqual([e.title for e in found], ['', '', 'Late practice', 'Late practice'])
        self.assertEqual(found[0].series_id, found[1].series_id)
        self.assertEqual(found[2].series_id, found[3].series_id)
        self.assertNotEqual(found[0].series_id, found[2].series_id)
        self.assertEqual((found[0].series.until, found[2].series.until), (found[1].date, found[3].date))
        # Lengthening them past the gap between them is refused.
        self.assertIn('run into the next', self.change(data['events'][0], 'all', expect=400, end=18 * 60 + 8 * 1440)['error'])

    def test_cancelling_a_series(self):
        events = self.weekly()
        Notification.objects.all().delete()
        res = client_for(self.coach).delete(f'/api/team-events/{events[1]["id"]}/?apply=following')
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual([e.canceled for e in TeamEvent.objects.order_by('date')], [False, True, True, True])
        self.assertEqual(self.kinds(self.parent), ['team_event_canceled'])
        self.assertIn('just this one', client_for(self.coach).delete(f'/api/team-events/{events[0]["id"]}/?apply=some').data['error'])

    def test_extending_a_series_or_ending_it_early(self):
        events = self.weekly(weeks=1, notes='Bring water')
        url = f'/api/event-series/{events[0]["series"]["id"]}/'
        # Through 3 weeks from the first: two more, like the last one.
        res = client_for(self.coach).put(url, {'until': (self.day + timedelta(weeks=3)).isoformat()}, format='json')
        self.assertEqual(res.status_code, 200, res.data)
        found = list(TeamEvent.objects.order_by('date'))
        self.assertEqual([(e.date, e.notes, e.series_id) for e in found], [(self.day + timedelta(weeks=w), 'Bring water', found[0].series_id) for w in range(4)])
        # Ending after the second cancels the last two.
        Notification.objects.all().delete()
        res = client_for(self.coach).put(url, {'until': (self.day + timedelta(weeks=1)).isoformat()}, format='json')
        self.assertEqual([e.canceled for e in TeamEvent.objects.order_by('date')], [False, False, True, True])
        self.assertEqual(self.kinds(self.parent), ['team_event_canceled'])
        self.assertEqual(client_for(self.parent).put(url, {'until': self.day.isoformat()}, format='json').status_code, 403)
        self.assertEqual(client_for(self.stranger).put(url, {'until': self.day.isoformat()}, format='json').status_code, 404)

    def test_changes_and_cancelling_tell_the_team(self):
        event = self.add()['events'][0]
        body = {'kind': 'practice', 'date': event['date'], 'start': event['start'], 'end': event['end'], 'locationName': 'Lincoln Gym', 'notes': 'Bring water'}
        # Just notes: nobody is told.
        client_for(self.coach).put(f'/api/team-events/{event["id"]}/', body, format='json')
        self.assertEqual(self.kinds(self.parent), ['team_event_added'])
        client_for(self.coach).put(f'/api/team-events/{event["id"]}/', body | {'start': 16 * 60}, format='json')
        self.assertEqual(self.kinds(self.parent)[0], 'team_event_changed')
        schedule = client_for(self.coach).delete(f'/api/team-events/{event["id"]}/').data
        self.assertTrue(schedule['events'][0]['canceled'])
        self.assertEqual(self.kinds(self.parent)[0], 'team_event_canceled')
        self.assertIn("can't be changed", client_for(self.coach).put(f'/api/team-events/{event["id"]}/', body, format='json').data['error'])

    def test_families_answer_and_coaches_see_every_answer(self):
        event = self.add()['events'][0]
        rsvp = lambda user, player, answer: client_for(user).put(f'/api/team-events/{event["id"]}/rsvp/', {'playerId': player.id, 'answer': answer}, format='json')
        self.assertEqual(rsvp(self.parent, self.kim, 'going').status_code, 200)
        self.assertEqual(rsvp(self.parent, self.adult, 'going').status_code, 403)
        self.assertEqual(rsvp(self.coach, self.kim, 'going').status_code, 403)
        family = rsvp(self.adult, self.adult, 'maybe').data['events'][0]
        self.assertEqual((family['counts'], [y['answer'] for y in family['yours']]), ({'going': 1, 'maybe': 1, 'not_going': 0, 'none': 0}, ['maybe']))
        self.assertNotIn('answers', family)
        answers = client_for(self.coach).get(f'/api/teams/{self.team.id}/events/').data['events'][0]['answers']
        self.assertEqual(sorted((a['player']['firstName'], a['answer']) for a in answers), [('Ash', 'maybe'), ('Kim', 'going')])

    def test_youth_answer_for_themselves_once_a_parent_lets_them(self):
        event = self.add()['events'][0]
        url = f'/api/team-events/{event["id"]}/rsvp/'
        res = client_for(self.kim).put(url, {'playerId': self.kim.id, 'answer': 'going'}, format='json')
        self.assertEqual((res.status_code, res.data['error']), (403, 'Ask a parent to answer for you.'))
        # They see their own answer, to ask a parent for one.
        yours = client_for(self.kim).get(f'/api/teams/{self.team.id}/events/').data['events'][0]['yours']
        self.assertEqual([(y['answer'], y['askParent']) for y in yours], [(None, True)])
        self.kim.can_rsvp = True
        self.kim.save()
        res = client_for(self.kim).put(url, {'playerId': self.kim.id, 'answer': 'going'}, format='json')
        self.assertEqual([y['answer'] for y in res.data['events'][0]['yours']], ['going'])

    def test_past_events_are_listed_apart(self):
        TeamEvent.objects.create(team=self.team, kind='game', date=timezone.localdate() - timedelta(days=2), start=600, end=660)
        self.add()
        upcoming = client_for(self.parent).get(f'/api/teams/{self.team.id}/events/').data['events']
        past = client_for(self.parent).get(f'/api/teams/{self.team.id}/events/?past=1').data['events']
        self.assertEqual((len(upcoming), len(past), past[0]['kind']), (1, 1, 'game'))

    def test_events_that_run_overnight_or_for_days(self):
        # A lock-in from 8 PM to 8 AM the next day, and a weekend tournament.
        self.assertEqual(self.add(start=20 * 60, end=32 * 60)['events'][0]['end'], 32 * 60)
        self.add(kind='other', title='Tournament', date=(self.day + timedelta(days=1)).isoformat(), start=18 * 60, end=18 * 60 + 2 * 1440)
        self.assertIn('at most 14 days', self.add(expect=400, end=17 * 60 + 14 * 1440 + 1)['error'])

    def test_answers_close_when_it_starts(self):
        # Started yesterday and still going.
        event = TeamEvent.objects.create(team=self.team, kind='other', title='Camp', date=timezone.localdate() - timedelta(days=1), start=0, end=3 * 1440)
        self.assertEqual([e['id'] for e in client_for(self.parent).get(f'/api/teams/{self.team.id}/events/').data['events']], [event.id])
        res = client_for(self.parent).put(f'/api/team-events/{event.id}/rsvp/', {'playerId': self.kim.id, 'answer': 'going'}, format='json')
        self.assertEqual(res.data['error'], "It's canceled or has already started.")
        # It's on the coach's day while it's going.
        day = client_for(self.coach).get('/api/coaching-day/').data
        self.assertEqual((day['date'], [e['id'] for e in day['teamEvents']]), (timezone.localdate().isoformat(), [event.id]))

    def test_time_zones(self):
        self.team.timezone = 'America/Denver'
        self.team.save()
        # An event is in the team's time zone unless it's somewhere else.
        schedule = self.add()
        self.assertEqual((schedule['timezone'], schedule['events'][0]['timezone']), ('America/Denver', 'America/Denver'))
        self.add(timezone='America/Denver')
        self.add(timezone='America/Chicago', date=(self.day + timedelta(days=1)).isoformat())
        self.assertEqual(list(self.team.events.values_list('timezone', flat=True)), ['America/Denver', 'America/Denver', 'America/Chicago'])
        self.assertIn('time zone from the list', self.add(expect=400, timezone='Mars/Olympus')['error'])
        # Families' calendars and notifications show it too.
        calendar = client_for(self.parent).get('/api/schedule/').data['teamEvents']
        self.assertEqual([e['timezone'] for e in calendar], ['America/Denver', 'America/Denver', 'America/Chicago'])
        notices = client_for(self.parent).get('/api/notifications/').data['notifications']
        self.assertEqual([n['teamEvent']['timezone'] for n in notices], ['America/Chicago', 'America/Denver', 'America/Denver'])

        # Whoever keeps the schedule moves the team; events already on it stay where they are, and new ones are in its new time zone.
        url = f'/api/teams/{self.team.id}/timezone/'
        self.assertEqual(client_for(self.parent).put(url, {'timezone': 'America/Chicago'}, format='json').status_code, 403)
        self.assertEqual(client_for(self.manager).put(url, {'timezone': 'Mars/Olympus'}, format='json').status_code, 400)
        res = client_for(self.manager).put(url, {'timezone': 'America/Chicago'}, format='json')
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual([e['timezone'] for e in res.data['events']], ['America/Denver', 'America/Denver', 'America/Chicago'])
        self.add(date=(self.day + timedelta(days=2)).isoformat())
        self.assertEqual(self.team.events.order_by('-id').first().timezone, 'America/Chicago')

    def test_new_teams_play_where_their_coach_coaches(self):
        self.coach.timezone = 'America/Denver'
        self.coach.save()
        made = client_for(self.coach).post('/api/teams/', {'name': 'Hawks'}, format='json').data
        self.assertEqual(Team.objects.get(pk=made['id']).timezone, 'America/Denver')
        # Their schedule's time zone is where they coach, even if they live somewhere else.
        client_for(self.coach).put('/api/coach-schedule/', {'timezone': 'America/Phoenix'}, format='json')
        made = client_for(self.coach).post('/api/teams/', {'name': 'Eagles'}, format='json').data
        self.assertEqual(Team.objects.get(pk=made['id']).timezone, 'America/Phoenix')


class PublicTeamPageTests(TestCase):
    def setUp(self):
        self.coach = User.objects.create_user('pat@example.com', None, first_name='Pat', is_coach=True)
        self.assistant = User.objects.create_user('al@example.com', None, first_name='Al', is_coach=True)
        self.stranger = User.objects.create_user('st@example.com', None, first_name='St', is_parent=True)
        self.kim = User.objects.create_user(None, None, first_name='Kim', type=User.Type.YOUTH, birth_date=date(2015, 5, 1))
        self.team = Team.objects.create(name='Westside Travel', created_by=self.coach)
        TeamStaff.objects.create(team=self.team, user=self.coach, role='head_coach')
        TeamStaff.objects.create(team=self.team, user=self.assistant, role='assistant')
        TeamMember.objects.create(team=self.team, player=self.kim)
        body = {'kind': 'practice', 'date': (timezone.localdate() + timedelta(days=3)).isoformat(), 'start': 17 * 60,
                'end': 18 * 60, 'locationName': 'Lincoln Gym', 'address': '1 Main St', 'notes': 'Bring water'}
        client_for(self.coach).post(f'/api/teams/{self.team.id}/events/', body, format='json')

    def set_public(self, user, expect=200, **fields):
        body = {'publicPage': True, 'publicSchedule': 'hidden'} | fields
        res = client_for(user).put(f'/api/teams/{self.team.id}/public/', body, format='json')
        self.assertEqual(res.status_code, expect, res.data)
        return res.data

    def test_teams_are_private_until_their_coaches_make_a_public_page(self):
        anyone = APIClient()
        self.assertEqual(anyone.get(f'/api/teams/{self.team.id}/').status_code, 404)
        self.assertEqual(client_for(self.stranger).get(f'/api/teams/{self.team.id}/').status_code, 404)
        self.set_public(self.stranger, expect=404)
        # Any of its coaches or its manager can turn it on.
        self.assertEqual(self.set_public(self.assistant)['publicPage'], True)
        for client in (anyone, client_for(self.stranger)):
            page = client.get(f'/api/teams/{self.team.id}/').data
            self.assertEqual((page['publicView'], page['name'], page['publicSchedule']), (True, 'Westside Travel', 'hidden'))
            # Its coaches, but not how to reach them, and never its players.
            self.assertEqual([s['user']['firstName'] for s in page['staff']], ['Al', 'Pat'])
            self.assertNotIn('email', page['staff'][0])
            self.assertNotIn('roster', page)
            self.assertEqual(client.get(f'/api/teams/{self.team.id}/events/').status_code, 404)
            # Nor its photos and videos.
            self.assertIn(client.get(f'/api/teams/{self.team.id}/media/').status_code, (401, 404))
        # The team itself still sees its whole page.
        self.assertEqual(len(client_for(self.coach).get(f'/api/teams/{self.team.id}/').data['roster']), 1)
        # Strangers can't change anything.
        self.assertEqual(anyone.put(f'/api/teams/{self.team.id}/', {'name': 'Mine'}, format='json').status_code, 401)
        self.assertEqual(anyone.post(f'/api/teams/{self.team.id}/events/', {}, format='json').status_code, 401)
        self.assertEqual(client_for(self.stranger).post(f'/api/teams/{self.team.id}/events/', {}, format='json').status_code, 404)
        self.set_public(self.coach, publicPage=False)
        self.assertEqual(anyone.get(f'/api/teams/{self.team.id}/').status_code, 404)

    def test_the_public_schedule_shows_places_only_if_chosen(self):
        anyone = APIClient()
        self.set_public(self.coach, publicSchedule='times')
        [event] = anyone.get(f'/api/teams/{self.team.id}/events/').data['events']
        self.assertEqual((event['kind'], event['locationName'], event['address'], event['notes']), ('practice', '', '', ''))
        self.assertNotIn('counts', event)
        self.set_public(self.coach, publicSchedule='places')
        [event] = anyone.get(f'/api/teams/{self.team.id}/events/').data['events']
        self.assertEqual((event['locationName'], event['address'], event['notes']), ('Lincoln Gym', '1 Main St', ''))
        self.assertEqual(anyone.get(f'/api/teams/{self.team.id}/events/?past=1').data['events'], [])
        self.set_public(self.coach, expect=400, publicSchedule='everything')
