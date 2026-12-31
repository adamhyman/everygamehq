from datetime import date, timedelta

from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Link, Notification, User
from accounts.test_coaching import coach_team
from teams.models import Team, TeamEvent, TeamMember, TeamStaff

from .holidays import HOLIDAYS, days_off, easter, holiday_dates, orthodox_easter, rosh_hashana
from .models import LOCATION_COLORS, CanceledSignup, CoachEvent


class HolidayDateTests(SimpleTestCase):
    def test_easter(self):
        known = {2019: (4, 21), 2024: (3, 31), 2025: (4, 20), 2026: (4, 5), 2027: (3, 28), 2038: (4, 25)}
        for year, (month, day) in known.items():
            self.assertEqual(easter(year), date(year, month, day), year)

    def test_holidays_around_easter(self):
        self.assertEqual(holiday_dates('good_friday', 2026), [date(2026, 4, 3)])
        self.assertEqual(holiday_dates('pentecost', 2026), [date(2026, 5, 24)])
        self.assertEqual(holiday_dates('pentecost', 2025), [date(2025, 6, 8)])
        known = {2023: (4, 16), 2024: (5, 5), 2025: (4, 20), 2026: (4, 12), 2027: (5, 2), 2028: (4, 16), 2029: (4, 8)}
        for year, (month, day) in known.items():
            self.assertEqual(orthodox_easter(year), date(year, month, day), year)
        self.assertEqual(holiday_dates('orthodox_good_friday', 2024), [date(2024, 5, 3)])

    def test_rosh_hashana_and_yom_kippur(self):
        known = {2019: (9, 30), 2023: (9, 16), 2024: (10, 3), 2025: (9, 23), 2026: (9, 12), 2027: (10, 2)}
        for year, (month, day) in known.items():
            self.assertEqual(rosh_hashana(year), date(year, month, day), year)
        self.assertEqual(holiday_dates('rosh_hashana', 2026), [date(2026, 9, 12), date(2026, 9, 13)])
        self.assertEqual(holiday_dates('yom_kippur', 2026), [date(2026, 9, 21)])
        self.assertEqual(holiday_dates('yom_kippur', 2024), [date(2024, 10, 12)])

    def test_passover_shavuot_and_sukkot(self):
        d = lambda *days: [date.fromisoformat(x) for x in days]
        self.assertEqual(holiday_dates('passover', 2025), d('2025-04-13', '2025-04-14', '2025-04-19', '2025-04-20'))
        self.assertEqual(holiday_dates('passover_chol_hamoed', 2025), d('2025-04-15', '2025-04-16', '2025-04-17', '2025-04-18'))
        self.assertEqual(holiday_dates('passover', 2024)[0], date(2024, 4, 23))
        # Purim is in Adar II in a leap year, like 2024.
        self.assertEqual(holiday_dates('purim', 2024), [date(2024, 3, 24)])
        self.assertEqual(holiday_dates('purim', 2025), [date(2025, 3, 14)])
        self.assertEqual(holiday_dates('purim', 2026), [date(2026, 3, 3)])
        self.assertEqual(holiday_dates('purim', 2027), [date(2027, 3, 23)])
        self.assertEqual(holiday_dates('passover', 2026)[0], date(2026, 4, 2))
        self.assertEqual(holiday_dates('shavuot', 2024), d('2024-06-12', '2024-06-13'))
        self.assertEqual(holiday_dates('shavuot', 2025), d('2025-06-02', '2025-06-03'))
        # Sukkot's Yom Tov includes Shemini Atzeret and Simchat Torah.
        self.assertEqual(holiday_dates('sukkot', 2024), d('2024-10-17', '2024-10-18', '2024-10-24', '2024-10-25'))
        self.assertEqual(holiday_dates('sukkot_chol_hamoed', 2024), d('2024-10-19', '2024-10-20', '2024-10-21', '2024-10-22', '2024-10-23'))

    def test_holidays_on_set_weekdays(self):
        self.assertEqual(holiday_dates('mothers_day', 2026), [date(2026, 5, 10)])
        self.assertEqual(holiday_dates('fathers_day', 2026), [date(2026, 6, 21)])
        self.assertEqual(holiday_dates('memorial_day', 2026), [date(2026, 5, 25)])
        self.assertEqual(holiday_dates('mlk_day', 2027), [date(2027, 1, 18)])
        self.assertEqual(holiday_dates('thanksgiving', 2026), [date(2026, 11, 26)])
        self.assertEqual(holiday_dates('black_friday', 2026), [date(2026, 11, 27)])

    def test_fixed_holidays_on_weekends_also_take_the_observed_day(self):
        self.assertEqual(holiday_dates('independence_day', 2026), [date(2026, 7, 3), date(2026, 7, 4)])
        self.assertEqual(holiday_dates('christmas', 2022), [date(2022, 12, 25), date(2022, 12, 26)])
        self.assertEqual(holiday_dates('christmas', 2025), [date(2025, 12, 25)])
        # New Year's Day 2028 is a Saturday, so the day off is in 2027.
        self.assertEqual(days_off(['new_years_day'], date(2027, 12, 1), date(2027, 12, 31)), {date(2027, 12, 31): "New Year's Day"})

    def test_every_listed_holiday(self):
        groups = [group for _, group, _ in HOLIDAYS.values()]
        self.assertEqual((groups.count('public'), groups.count('federal'), groups.count('other')), (6, 5, 21))
        self.assertEqual(HOLIDAYS['presidents_day'][0], "Washington's Birthday")
        for key in ['easter', 'easter_monday', 'mothers_day', 'fathers_day', 'black_friday', 'christmas_eve', 'new_years_eve',
                    'orthodox_christmas', 'armenian_christmas', 'rosh_hashana', 'yom_kippur']:
            self.assertIn(key, HOLIDAYS)
        self.assertEqual(holiday_dates('orthodox_christmas', 2027), [date(2027, 1, 7)])
        self.assertEqual(holiday_dates('armenian_christmas', 2027), [date(2027, 1, 6)])
        self.assertEqual(holiday_dates('easter_monday', 2026), [date(2026, 4, 6)])
        self.assertEqual(holiday_dates('easter_monday', 2024), [date(2024, 4, 1)])


class CoachScheduleTests(TestCase):
    def setUp(self):
        self.coach = User.objects.create_user('coach@example.com', 'pw-12345678', is_coach=True)
        self.client = APIClient()
        self.client.force_authenticate(self.coach)

    def put(self, **body):
        return self.client.put('/api/coach-schedule/', body, format='json')

    def week_of(self, start='2026-12-21', days=7):
        res = self.client.get(f'/api/coach-schedule/calendar/?start={start}&days={days}')
        self.assertEqual(res.status_code, 200, res.data)
        return {d['date']: d for d in res.data['days']}

    def test_weekly_hours_repeat_every_week(self):
        # Mondays 3-6 PM, with overlapping and unsorted times merged.
        res = self.put(weekly={'0': [[1020, 1080], [900, 1050]], '2': [[540, 600]]})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['weekly'], {'0': [[900, 1080]], '2': [[540, 600]]})
        days = self.week_of('2026-11-30', 14)
        self.assertEqual(days['2026-11-30']['ranges'], [[900, 1080]])
        self.assertEqual(days['2026-12-07']['ranges'], [[900, 1080]])
        self.assertEqual(days['2026-12-09']['ranges'], [[540, 600]])
        self.assertEqual(days['2026-12-01']['ranges'], [])

    def test_bad_times_are_refused(self):
        for weekly in [{'0': [[600, 540]]}, {'0': [[0, 1500]]}, {'0': [[541, 600]]}, {'7': [[540, 600]]}, {'0': 'mornings'}]:
            self.assertEqual(self.put(weekly=weekly).status_code, 400, weekly)
        self.assertEqual(self.put(daysOff=['groundhog_day']).status_code, 400)
        self.assertEqual(self.put(timezone='Mars/Olympus').status_code, 400)

    def test_holidays_off(self):
        everyday = {str(d): [[540, 1020]] for d in range(7)}
        self.put(weekly=everyday, daysOff=['christmas_eve', 'christmas'], timezone='America/New_York')
        days = self.week_of()
        self.assertEqual(days['2026-12-24'], {'date': '2026-12-24', 'ranges': [], 'openRanges': [], 'travel': [], 'holiday': 'Christmas Eve', 'changed': False, 'override': False, 'events': [], 'teamEvents': [], 'signedUp': []})
        self.assertEqual(days['2026-12-25']['holiday'], 'Christmas Day')
        self.assertEqual(days['2026-12-26']['ranges'], [[540, 1020]])
        self.assertEqual(self.client.get('/api/coach-schedule/').data['timezone'], 'America/New_York')

    def test_a_date_can_add_or_remove_time(self):
        self.put(weekly={'0': [[900, 1080]]}, daysOff=['christmas_eve'])
        # Extra time on a Tuesday, a Monday off, and working on Christmas Eve after all.
        self.client.put('/api/coach-schedule/dates/2026-12-22/', {'ranges': [[600, 660]]}, format='json')
        self.client.put('/api/coach-schedule/dates/2026-12-21/', {'ranges': []}, format='json')
        res = self.client.put('/api/coach-schedule/dates/2026-12-24/', {'ranges': [[540, 720]]}, format='json')
        self.assertEqual(res.data, {'date': '2026-12-24', 'ranges': [[540, 720]], 'openRanges': [[540, 720]], 'travel': [], 'holiday': 'Christmas Eve', 'changed': True, 'override': True, 'events': [], 'teamEvents': [], 'signedUp': []})
        days = self.week_of(days=8)
        self.assertEqual(days['2026-12-22']['ranges'], [[600, 660]])
        self.assertEqual(days['2026-12-21']['ranges'], [])
        self.assertEqual(days['2026-12-24']['ranges'], [[540, 720]])
        self.assertEqual(days['2026-12-28']['ranges'], [[900, 1080]])

        # Going back to the usual hours.
        res = self.client.delete('/api/coach-schedule/dates/2026-12-21/')
        self.assertEqual(res.data['ranges'], [[900, 1080]])
        self.assertFalse(res.data['changed'])

    def test_only_coaches(self):
        parent = User.objects.create_user('parent@example.com', 'pw-12345678', is_parent=True)
        client = APIClient()
        client.force_authenticate(parent)
        self.assertEqual(client.get('/api/coach-schedule/').status_code, 403)
        self.assertEqual(APIClient().get('/api/coach-schedule/').status_code, 401)

    def test_old_addresses_still_work(self):
        # Phone apps from before the rename use /api/availability/.
        self.put(timezone='America/New_York')
        self.assertEqual(self.client.get('/api/availability/').data['timezone'], 'America/New_York')
        self.client.put('/api/availability/dates/2026-12-22/', {'ranges': [[600, 660]]}, format='json')
        self.assertEqual(self.week_of()['2026-12-22']['ranges'], [[600, 660]])
        res = self.client.get('/api/availability/calendar/?start=2026-12-22&days=1')
        self.assertEqual(res.data['days'][0]['ranges'], [[600, 660]])
        self.assertEqual(self.client.get('/api/availability/holidays/?year=2026').status_code, 200)

    def test_holiday_list_has_this_years_dates(self):
        res = self.client.get('/api/coach-schedule/holidays/?year=2026')
        easter_row = next(h for h in res.data if h['key'] == 'easter')
        self.assertEqual(easter_row, {'key': 'easter', 'name': 'Easter', 'group': 'other', 'dates': ['2026-04-05'], 'partOf': None})
        self.assertEqual(self.client.get('/api/coach-schedule/holidays/?year=soon').status_code, 400)

    def test_calendar_needs_a_start_and_a_short_range(self):
        self.assertEqual(self.client.get('/api/coach-schedule/calendar/').status_code, 400)
        self.assertEqual(self.client.get('/api/coach-schedule/calendar/?start=2026-12-01&days=400').status_code, 400)
        self.assertEqual(self.client.put('/api/coach-schedule/dates/someday/', {'ranges': []}, format='json').status_code, 400)


class LocationAndEventTests(TestCase):
    def setUp(self):
        self.coach = User.objects.create_user('coach@example.com', 'pw-12345678', is_coach=True)
        self.client = APIClient()
        self.client.force_authenticate(self.coach)
        self.park = self.add_location('Roxbury Park', '471 S Roxbury Dr')
        self.gym = self.add_location('Lincoln Gym')

    def add_location(self, name, address=''):
        res = self.client.post('/api/locations/', {'name': name, 'address': address}, format='json')
        self.assertEqual(res.status_code, 201, res.data)
        return res.data['id']

    def add_event(self, expect=201, **fields):
        body = {'title': 'Basketball Skills Clinic', 'date': '2026-12-22', 'start': 840, 'end': 960,
                'locationId': self.park} | fields
        res = self.client.post('/api/events/', body, format='json')
        self.assertEqual(res.status_code, expect, res.data)
        return res.data

    def day(self, iso):
        return self.client.get(f'/api/coach-schedule/calendar/?start={iso}&days=1').data['days'][0]

    def test_locations(self):
        res = self.client.get('/api/locations/')
        self.assertEqual([l['name'] for l in res.data], ['Lincoln Gym', 'Roxbury Park'])
        self.assertEqual(res.data[1]['address'], '471 S Roxbury Dr')
        res = self.client.put(f'/api/locations/{self.gym}/', {'name': 'Lincoln HS Gym'}, format='json')
        self.assertEqual(res.data['name'], 'Lincoln HS Gym')
        self.assertEqual(self.client.post('/api/locations/', {'name': ' '}, format='json').status_code, 400)

    def test_location_colors(self):
        colors = {l['name']: l['color'] for l in self.client.get('/api/locations/').data}
        # Each new one gets the next color nobody is using.
        self.assertEqual(colors, {'Roxbury Park': LOCATION_COLORS[0], 'Lincoln Gym': LOCATION_COLORS[1]})
        res = self.client.put(f'/api/locations/{self.park}/', {'name': 'Roxbury Park', 'color': '#ABCDEF'}, format='json')
        self.assertEqual(res.data['color'], '#abcdef')
        # Not sending it keeps it.
        res = self.client.put(f'/api/locations/{self.park}/', {'name': 'Roxbury Park'}, format='json')
        self.assertEqual(res.data['color'], '#abcdef')
        self.assertEqual(self.client.post('/api/locations/', {'name': 'Gym', 'color': '#123'}, format='json').status_code, 400)
        res = self.client.post('/api/locations/', {'name': 'Field', 'color': '#00ff00'}, format='json')
        self.assertEqual(res.data['color'], '#00ff00')
        # Roxbury Park no longer uses the first color, so it's free again.
        self.assertEqual(self.client.post('/api/locations/', {'name': 'Court'}, format='json').data['color'], LOCATION_COLORS[0])

    def multisport(self):
        self.coach.beta_features = ['multisport']
        self.coach.sports = ['basketball', 'soccer']
        self.coach.save()

    def test_a_location_is_for_some_of_the_coachs_sports(self):
        # Without the multi-sport beta, every location is basketball.
        self.assertEqual(self.client.get('/api/locations/').data[0]['sports'], ['basketball'])
        res = self.client.post('/api/locations/', {'name': 'Field 3', 'sports': ['soccer']}, format='json')
        self.assertEqual(res.data['error'], 'Choose sports you coach.')
        self.multisport()
        res = self.client.post('/api/locations/', {'name': 'Field 3', 'sports': ['soccer']}, format='json')
        self.assertEqual(res.data['sports'], ['soccer'])
        # Renaming keeps them; they can be changed to others of their sports, more than one, each once.
        res = self.client.put(f'/api/locations/{res.data["id"]}/', {'name': 'Field 4'}, format='json')
        self.assertEqual(res.data['sports'], ['soccer'])
        res = self.client.put(f'/api/locations/{self.gym}/', {'name': 'Lincoln Gym', 'sports': ['basketball', 'soccer', 'soccer']}, format='json')
        self.assertEqual(res.data['sports'], ['basketball', 'soccer'])
        for sports in ([], 'soccer', [3]):
            res = self.client.put(f'/api/locations/{self.gym}/', {'name': 'Lincoln Gym', 'sports': sports}, format='json')
            self.assertEqual(res.status_code, 400, sports)
        self.assertEqual(self.client.put(f'/api/locations/{self.gym}/', {'name': 'Lincoln Gym', 'sports': []}, format='json').data['error'],
                         'Choose at least one sport.')

    def test_a_location_keeps_a_sport_the_coach_stopped_coaching(self):
        self.multisport()
        self.client.put(f'/api/locations/{self.gym}/', {'name': 'Lincoln Gym', 'sports': ['basketball', 'soccer']}, format='json')
        self.coach.sports = ['basketball']
        self.coach.save()
        res = self.client.put(f'/api/locations/{self.gym}/', {'name': 'Lincoln HS Gym', 'sports': ['soccer', 'basketball']}, format='json')
        self.assertEqual(res.data['sports'], ['soccer', 'basketball'])
        # But it can't be added again once it's off.
        self.client.put(f'/api/locations/{self.gym}/', {'name': 'Lincoln HS Gym', 'sports': ['basketball']}, format='json')
        res = self.client.put(f'/api/locations/{self.gym}/', {'name': 'Lincoln HS Gym', 'sports': ['basketball', 'soccer']}, format='json')
        self.assertEqual(res.status_code, 400)

    def test_an_event_is_for_one_of_its_locations_sports(self):
        self.multisport()
        self.client.put(f'/api/locations/{self.gym}/', {'name': 'Lincoln Gym', 'sports': ['basketball', 'soccer']}, format='json')
        # Left off, it's the location's first.
        self.assertEqual(self.add_event(locationId=self.gym)['sport'], 'basketball')
        event = self.add_event(locationId=self.gym, sport='soccer')
        self.assertEqual(event['sport'], 'soccer')
        res = self.add_event(expect=400, locationId=self.park, sport='soccer')
        self.assertEqual(res['error'], 'Choose one of the sports at Roxbury Park.')
        body = {k: event[k] for k in ('title', 'date', 'start', 'end', 'locationId')}
        # A change that doesn't send it keeps it.
        res = self.client.put(f'/api/events/{event["id"]}/', body | {'title': 'Soccer Clinic'}, format='json')
        self.assertEqual(res.data['sport'], 'soccer')
        # Taking soccer off the gym doesn't change the event, even when it's changed again.
        self.client.put(f'/api/locations/{self.gym}/', {'name': 'Lincoln Gym', 'sports': ['basketball']}, format='json')
        res = self.client.put(f'/api/events/{event["id"]}/', body | {'sport': 'soccer'}, format='json')
        self.assertEqual((res.status_code, res.data['sport']), (200, 'soccer'))
        # Moving it to a location without its sport takes that location's.
        res = self.client.put(f'/api/events/{event["id"]}/', body | {'locationId': self.park}, format='json')
        self.assertEqual(res.data['sport'], 'basketball')
        res = self.client.put(f'/api/events/{event["id"]}/', body | {'sport': 'soccer'}, format='json')
        self.assertEqual(res.status_code, 400)

    def test_hours_can_be_at_a_location(self):
        # Tuesdays: 9-12 at the park, 1-3 at the gym, 3-5 anywhere.
        weekly = {'1': [[540, 720, [self.park]], [780, 900, [self.gym]], [900, 1020]]}
        res = self.client.put('/api/coach-schedule/', {'weekly': weekly}, format='json')
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(self.day('2026-12-15')['ranges'], [[540, 720, [self.park]], [780, 900, [self.gym]], [900, 1020]])

    def test_hours_can_be_at_several_locations(self):
        weekly = {'1': [[540, 720, [self.gym, self.park, self.gym]], [720, 780, []]]}
        res = self.client.put('/api/coach-schedule/', {'weekly': weekly}, format='json')
        self.assertEqual(res.status_code, 200, res.data)
        # Sorted without repeats, and an empty list is any location.
        self.assertEqual(res.data['weekly'], {'1': [[540, 720, sorted([self.park, self.gym])], [720, 780]]})

    def test_a_single_location_id_still_works(self):
        res = self.client.put('/api/coach-schedule/', {'weekly': {'1': [[540, 720, self.park]]}}, format='json')
        self.assertEqual(res.data['weekly'], {'1': [[540, 720, [self.park]]]})

    def test_times_at_different_locations_cant_overlap(self):
        for second in [[self.gym], [self.park, self.gym]]:
            weekly = {'1': [[540, 720, [self.park]], [660, 780, second]]}
            res = self.client.put('/api/coach-schedule/', {'weekly': weekly}, format='json')
            self.assertEqual(res.status_code, 400)
        # Back to back is fine, and the same places merge.
        both = sorted([self.park, self.gym])
        weekly = {'1': [[540, 720, [self.park]], [720, 780, both], [780, 840, both[::-1]]]}
        res = self.client.put('/api/coach-schedule/', {'weekly': weekly}, format='json')
        self.assertEqual(res.data['weekly'], {'1': [[540, 720, [self.park]], [720, 840, both]]})

    def test_only_your_own_locations(self):
        other = User.objects.create_user('other@example.com', 'pw-12345678', is_coach=True)
        theirs = APIClient()
        theirs.force_authenticate(other)
        res = theirs.put('/api/coach-schedule/', {'weekly': {'1': [[540, 720, [self.park]]]}}, format='json')
        self.assertEqual(res.data['error'], 'Unknown location.')
        res = theirs.post('/api/events/', {'title': 'X', 'date': '2026-12-22', 'start': 840, 'end': 960, 'locationId': self.park}, format='json')
        self.assertEqual(res.status_code, 400)
        self.assertEqual(theirs.delete(f'/api/locations/{self.park}/').status_code, 404)

    def test_event_takes_its_time_out_of_the_hours(self):
        self.client.put('/api/coach-schedule/', {'weekly': {'1': [[540, 1080, [self.park]]]}}, format='json')
        event = self.add_event(description='Ages 10-14')
        self.assertEqual(event['locationName'], 'Roxbury Park')
        self.assertEqual((event['start'], event['end']), (840, 960))
        day = self.day('2026-12-22')
        self.assertEqual(day['ranges'], [[540, 840, [self.park]], [960, 1080, [self.park]]])
        self.assertEqual([e['title'] for e in day['events']], ['Basketball Skills Clinic'])

    def test_edit_and_delete_events(self):
        event = self.add_event()
        res = self.client.put(f'/api/events/{event["id"]}/', {'title': 'Shooting Clinic', 'date': '2026-12-23', 'start': 600, 'end': 720, 'locationId': self.gym}, format='json')
        self.assertEqual((res.data['title'], res.data['date'], res.data['locationName']), ('Shooting Clinic', '2026-12-23', 'Lincoln Gym'))
        res = self.client.get('/api/events/?start=2026-12-01&end=2026-12-31')
        self.assertEqual([e['title'] for e in res.data], ['Shooting Clinic'])
        self.assertEqual(self.client.delete(f'/api/events/{event["id"]}/').status_code, 204)
        self.assertEqual(self.client.get('/api/events/?start=2026-12-01&end=2026-12-31').data, [])

    def test_future_and_past_events(self):
        for title, day in [('Old', '2000-01-01'), ('Older', '1999-06-01'), ('Soon', '2098-01-01'), ('Far off', '2099-12-31')]:
            self.add_event(title=title, date=day)
        self.assertEqual([e['title'] for e in self.client.get('/api/events/').data], ['Soon', 'Far off'])
        self.assertEqual([e['title'] for e in self.client.get('/api/events/?when=past').data], ['Old', 'Older'])

    def test_an_event_can_add_a_place(self):
        event = self.add_event(locationId=None, newLocation={'name': 'Beverly Hills High', 'address': '241 S Moreno Dr'})
        self.assertEqual((event['locationName'], event['locationAddress']), ('Beverly Hills High', '241 S Moreno Dr'))
        self.assertIn('Beverly Hills High', [l['name'] for l in self.client.get('/api/locations/').data])
        self.add_event(expect=400, newLocation={'name': 'No Address'})
        # A refused event doesn't leave its new place behind.
        self.add_event(expect=400, title='', newLocation={'name': 'Nowhere', 'address': '1 Main St'})
        self.add_event(expect=400, slug='x', newLocation={'name': 'Nowhere', 'address': '1 Main St'})
        self.assertNotIn('Nowhere', [l['name'] for l in self.client.get('/api/locations/').data])

    def test_an_events_new_place_can_be_left_off_their_locations(self):
        event = self.add_event(locationId=None, newLocation={'name': 'Grandma\'s Driveway', 'address': '9 Elm St', 'save': False})
        self.assertEqual(event['locationName'], "Grandma's Driveway")
        self.assertNotIn("Grandma's Driveway", [l['name'] for l in self.client.get('/api/locations/').data])
        # Editing the event keeps its place.
        body = {k: event[k] for k in ('title', 'date', 'start', 'end', 'locationId')} | {'title': 'Moved Clinic'}
        res = self.client.put(f'/api/events/{event["id"]}/', body, format='json')
        self.assertEqual((res.status_code, res.data['locationName']), (200, "Grandma's Driveway"))
        # But another event can't use it.
        self.add_event(expect=400, locationId=event['locationId'])

    def test_an_events_new_place_is_for_the_sport_chosen(self):
        place = {'name': 'Field 3', 'address': '1 Main St', 'sports': ['soccer', 'basketball']}
        self.add_event(expect=400, locationId=None, newLocation=place)
        self.multisport()
        self.assertEqual(self.add_event(locationId=None, newLocation=place, sport='basketball')['sport'], 'basketball')
        self.add_event(locationId=None, newLocation={'name': 'Gym 2', 'address': '2 Main St'})
        sports = {l['name']: l['sports'] for l in self.client.get('/api/locations/').data}
        self.assertEqual((sports['Field 3'], sports['Gym 2']), (['soccer', 'basketball'], ['basketball']))

    def test_bad_events_are_refused(self):
        for fields in [{'title': ''}, {'date': 'tomorrow'}, {'start': 960, 'end': 840}, {'start': 845},
                       {'locationId': None}, {'locationId': 99999}, {'start': 1440, 'end': 1500}]:
            self.add_event(expect=400, **fields)
        # It can end on a later date, but not more than 14 days after it starts.
        self.assertIn('at most 14 days', self.add_event(expect=400, start=840, end=840 + 14 * 1440 + 15)['error'])

    def test_events_that_run_past_midnight_and_for_days(self):
        self.client.put('/api/coach-schedule/', {'timezone': 'America/Los_Angeles'}, format='json')
        for day in range(1, 8):
            self.client.put(f'/api/coach-schedule/dates/2099-03-0{day}/', {'ranges': [[0, 1440]]}, format='json')
        # 11 PM to 1 AM is listed on both dates, and takes time from each.
        self.add_event(title='Late Night', date='2099-03-01', start=1380, end=1500)
        days = self.client.get('/api/coach-schedule/calendar/?start=2099-03-01&days=2').data['days']
        self.assertEqual([[(e['title'], e['scheduleTimes']) for e in d['events']] for d in days], [
            [('Late Night', {'start': 1380, 'end': 1440, 'day': 1, 'days': 2})],
            [('Late Night', {'start': 0, 'end': 60, 'day': 2, 'days': 2})],
        ])
        self.assertEqual([d['ranges'] for d in days], [[[0, 1380]], [[60, 1440]]])
        # Friday 6 PM to Sunday 6 PM takes every hour of Saturday, even looking from Saturday on.
        self.add_event(title='Tournament', date='2099-03-04', start=1080, end=1080 + 2 * 1440)
        saturday = self.day('2099-03-05')
        self.assertEqual(([e['scheduleTimes'] for e in saturday['events']], saturday['ranges']),
                         ([{'start': 0, 'end': 1440, 'day': 2, 'days': 3}], []))
        self.assertEqual(self.day('2099-03-06')['ranges'], [[1080, 1440]])
        # Ending at midnight doesn't put it on the next date.
        self.add_event(title='Evening', date='2099-03-07', start=1200, end=1440)
        self.assertEqual(self.day('2099-03-07')['events'][0]['scheduleTimes'], {'start': 1200, 'end': 1440, 'day': 1, 'days': 1})

    def test_events_still_going_are_upcoming(self):
        today = timezone.localdate()
        # Started two days ago and ends two days from now, wherever it is.
        going = self.add_event(title='Camp', date=(today - timedelta(days=2)).isoformat(), start=0, end=4 * 1440)
        ended = self.add_event(title='Over', date=(today - timedelta(days=3)).isoformat(), start=600, end=660)
        self.assertEqual([e['id'] for e in self.client.get('/api/events/').data], [going['id']])
        self.assertEqual([e['id'] for e in self.client.get('/api/events/?when=past').data], [ended['id']])
        self.coach.username = 'cam'
        self.coach.birth_date = date(1980, 1, 1)
        self.coach.save()
        self.assertEqual([e['id'] for e in self.client.get('/api/people/coach/cam/').data['events']], [going['id']])
        page = self.client.get(f'/api/events/{going["id"]}/page/').data
        self.assertEqual((page['past'], page['started']), (False, True))

    def test_removing_a_location_keeps_its_events_but_not_its_hours(self):
        weekly = {'1': [[540, 720, [self.park]], [780, 900, [self.gym]], [900, 960, [self.park, self.gym]]]}
        self.client.put('/api/coach-schedule/', {'weekly': weekly}, format='json')
        self.client.put('/api/coach-schedule/dates/2099-01-06/', {'ranges': [[600, 660, [self.park]]]}, format='json')
        event = self.add_event()
        self.assertEqual(self.client.delete(f'/api/locations/{self.park}/').status_code, 204)

        self.assertEqual([l['name'] for l in self.client.get('/api/locations/').data], ['Lincoln Gym'])
        self.assertEqual(len(self.client.get('/api/locations/?all=1').data), 2)
        # Times that were also at the gym stay, just at the gym.
        self.assertEqual(self.client.get('/api/coach-schedule/').data['weekly'], {'1': [[780, 900, [self.gym]], [900, 960, [self.gym]]]})
        self.assertEqual(self.day('2099-01-06')['ranges'], [])
        self.assertEqual(self.client.get('/api/events/?start=2026-12-22&end=2026-12-22').data[0]['locationName'], 'Roxbury Park')
        # New events can't use it.
        self.add_event(expect=400)
        self.assertEqual(event['locationId'], self.park)

    def test_events_somewhere_else_are_in_the_coachs_time(self):
        self.client.put('/api/coach-schedule/', {'timezone': 'America/Los_Angeles'}, format='json')
        self.client.put('/api/coach-schedule/dates/2099-01-10/', {'ranges': [[480, 720]]}, format='json')
        team = Team.objects.create(name='Westside', timezone='America/Los_Angeles', created_by=self.coach)
        TeamStaff.objects.create(team=team, user=self.coach, role='head_coach')
        # An away game, 10 to 11 AM in Denver: 9 to 10 AM for the coach, from 8:30 when players arrive.
        TeamEvent.objects.create(
            team=team, kind='game', date=date(2099, 1, 10), start=600, end=660, arrive=570, timezone='America/Denver',
        )
        day = self.day('2099-01-10')
        self.assertEqual(day['ranges'], [[480, 510], [600, 720]])
        game = day['teamEvents'][0]
        self.assertEqual((game['start'], game['timezone']), (600, 'America/Denver'))
        self.assertEqual(game['scheduleTimes'], {'start': 540, 'end': 600, 'day': 1, 'days': 1, 'arrive': 510})

        # A camp from 1 to 3 AM in New York is 10 PM to midnight the night before for the coach, and one from 2 to 4
        # AM runs past midnight: 11 PM until 1 AM.
        self.add_event(date='2099-01-12', start=60, end=180, timezone='America/New_York')
        self.add_event(title='Late Camp', date='2099-01-13', start=120, end=240, timezone='America/New_York')
        for iso in ('2099-01-11', '2099-01-12', '2099-01-13'):
            self.client.put(f'/api/coach-schedule/dates/{iso}/', {'ranges': [[0, 1440]]}, format='json')
        days = {d['date']: d for d in self.client.get('/api/coach-schedule/calendar/?start=2099-01-11&days=3').data['days']}
        self.assertEqual([(e['title'], e['scheduleTimes']) for e in days['2099-01-11']['events']],
                         [('Basketball Skills Clinic', {'start': 1320, 'end': 1440, 'day': 1, 'days': 1})])
        self.assertEqual([(e['title'], e['scheduleTimes']) for e in days['2099-01-12']['events']],
                         [('Late Camp', {'start': 1380, 'end': 1440, 'day': 1, 'days': 2})])
        self.assertEqual(days['2099-01-11']['ranges'], [[0, 1320]])
        self.assertEqual(days['2099-01-12']['ranges'], [[0, 1380]])
        # Its first hour after midnight is the next date's, and it's listed there too.
        self.assertEqual(days['2099-01-13']['ranges'], [[60, 1440]])
        self.assertEqual([(e['title'], e['scheduleTimes']) for e in days['2099-01-13']['events']],
                         [('Late Camp', {'start': 0, 'end': 60, 'day': 2, 'days': 2})])

    def test_team_events_take_time_out_of_the_hours(self):
        self.client.put('/api/coach-schedule/dates/2099-01-06/', {'ranges': [[540, 1260]]}, format='json')
        team = Team.objects.create(name='Westside', created_by=self.coach)
        TeamStaff.objects.create(team=team, user=self.coach, role='assistant')
        TeamEvent.objects.create(team=team, kind='game', date=date(2099, 1, 6), start=1020, end=1140, arrive=990)
        TeamEvent.objects.create(team=team, kind='practice', date=date(2099, 1, 6), start=600, end=660, canceled=True)
        not_theirs = Team.objects.create(name='Eastside', created_by=self.coach)
        TeamEvent.objects.create(team=not_theirs, kind='practice', date=date(2099, 1, 6), start=720, end=780)
        day = self.day('2099-01-06')
        # From when players arrive; canceled ones and other teams' don't count. Canceled ones are still shown.
        self.assertEqual(day['ranges'], [[540, 990], [1140, 1260]])
        self.assertEqual([(e['team']['name'], e['kind'], e['canceled'], e['youRun']) for e in day['teamEvents']],
                         [('Westside', 'practice', True, True), ('Westside', 'game', False, True)])


    def test_time_zones(self):
        self.coach.timezone = 'America/Denver'
        self.coach.save()
        # Before they save a schedule, they coach where they live.
        self.assertEqual(self.client.get('/api/coach-schedule/').data['timezone'], 'America/Denver')
        self.assertEqual(self.add_event()['timezone'], 'America/Denver')
        self.add_event(timezone='America/Denver')
        camp = self.add_event(timezone='America/New_York', date='2026-12-23')
        self.assertEqual(camp['timezone'], 'America/New_York')
        self.assertIn('time zone from the list', self.add_event(expect=400, timezone='Mars/Olympus')['error'])
        # Moving the coach's schedule doesn't move events already made, only new ones.
        self.client.put('/api/coach-schedule/', {'timezone': 'America/Chicago'}, format='json')
        self.assertEqual([e['timezone'] for e in self.client.get('/api/events/?start=2026-12-01').data],
                         ['America/Denver', 'America/Denver', 'America/New_York'])
        self.assertEqual(self.add_event(date='2026-12-24')['timezone'], 'America/Chicago')
        self.assertEqual(self.client.get(f'/api/events/{camp["id"]}/page/').data['timezone'], 'America/New_York')



class TravelTimeTests(TestCase):
    def setUp(self):
        self.coach = User.objects.create_user('coach@example.com', 'pw-12345678', is_coach=True)
        self.client = APIClient()
        self.client.force_authenticate(self.coach)
        self.park = self.client.post('/api/locations/', {'name': 'Roxbury Park'}, format='json').data['id']
        self.gym = self.client.post('/api/locations/', {'name': 'Lincoln Gym'}, format='json').data['id']
        res = self.client.put('/api/coach-schedule/', {'travel': [[self.gym, self.park, 30]]}, format='json')
        self.assertEqual(res.data['travel'], [[min(self.park, self.gym), max(self.park, self.gym), 30]])

    def add_event(self, expect=201, **fields):
        body = {'title': 'Clinic', 'date': '2099-01-10', 'start': 600, 'end': 660, 'locationId': self.park} | fields
        res = self.client.post('/api/events/', body, format='json')
        self.assertEqual(res.status_code, expect, res.data)
        return res.data

    def day(self):
        return self.client.get('/api/coach-schedule/calendar/?start=2099-01-10&days=1').data['days'][0]

    def test_travel_times_must_be_between_the_coachs_locations(self):
        for travel in ([[self.park, self.park, 10]], [[self.park, 999, 10]], [[self.park, self.gym, 7]], 'soon'):
            res = self.client.put('/api/coach-schedule/', {'travel': travel}, format='json')
            self.assertEqual(res.status_code, 400, travel)
        # Removing a location removes its travel times.
        self.client.delete(f'/api/locations/{self.gym}/')
        self.assertEqual(self.client.get('/api/coach-schedule/').data['travel'], [])

    def test_free_hours_leave_time_to_get_between_locations(self):
        # Free 8 AM to 2 PM at either place, and noon to 2 PM anywhere.
        self.client.put('/api/coach-schedule/dates/2099-01-10/',
                        {'ranges': [[480, 720, [self.park, self.gym]], [720, 840]]}, format='json')
        self.add_event()  # 10 to 11 AM at the park
        day = self.day()
        self.assertEqual(day['ranges'], [[480, 600, sorted([self.park, self.gym])], [660, 720, sorted([self.park, self.gym])], [720, 840]])
        # The gym is 30 minutes away, so it's free until 9:30 and from 11:30. Anywhere stays as it is.
        self.assertEqual(day['openRanges'], [
            [480, 570, sorted([self.park, self.gym])], [570, 600, [self.park]],
            [660, 690, [self.park]], [690, 720, sorted([self.park, self.gym])], [720, 840],
        ])

    def test_travel_between_events_and_warnings(self):
        self.add_event()
        # Starting 15 minutes after the clinic ends, 30 minutes away: a warning, unless they save it anyway.
        res = self.add_event(expect=409, title='Camp', start=675, end=735, locationId=self.gym)
        self.assertIn('Clinic at Roxbury Park ends at 11:00 AM', res['error'])
        camp = self.add_event(title='Camp', start=675, end=735, locationId=self.gym, travelOk=True)
        self.assertEqual(self.day()['travel'], [
            {'start': 660, 'end': 690, 'minutes': 30, 'fromId': self.park, 'toId': self.gym, 'tooClose': True},
        ])
        # Moving it later is fine; changing it doesn't warn about itself.
        res = self.client.put(f'/api/events/{camp["id"]}/', {'title': 'Camp', 'date': '2099-01-10', 'start': 690,
                                                              'end': 750, 'locationId': self.gym}, format='json')
        self.assertEqual(res.status_code, 200, res.data)
        self.assertFalse(self.day()['travel'][0]['tooClose'])
        # Ending too close to one that starts later is a warning too, and at the same place there's no travel.
        self.add_event(expect=409, title='Early', start=540, end=585, locationId=self.gym)
        self.add_event(title='Early', start=540, end=600)

    def test_travel_after_an_event_that_ends_the_next_day(self):
        # Ends at 1 AM on the 11th at the park; something at the gym at 1:15 AM is too soon to get there.
        self.add_event(title='Lock-in', start=1200, end=1500)
        res = self.add_event(expect=409, title='Breakfast', date='2099-01-11', start=75, end=120, locationId=self.gym)
        self.assertIn('Lock-in at Roxbury Park ends at 1:00 AM', res['error'])

    def test_team_events_are_at_the_location_with_their_places_name(self):
        team = Team.objects.create(name='Westside', created_by=self.coach)
        TeamStaff.objects.create(team=team, user=self.coach, role='head_coach')
        TeamEvent.objects.create(team=team, kind='practice', date=date(2099, 1, 10), start=720, end=840,
                                 location_name=' lincoln gym ')
        self.add_event()  # 10 to 11 AM at the park leaves time to get there.
        res = self.add_event(expect=409, start=660, end=705)
        self.assertIn("Westside's practice at Lincoln Gym starts at 12:00 PM", res['error'])


@override_settings(WEB_APP_URL='https://web.example.com')
class EventSignupTests(TestCase):
    def setUp(self):
        self.coach = User.objects.create_user('coach@example.com', 'pw-12345678', is_coach=True, first_name='Cam')
        self.coach_client = APIClient()
        self.coach_client.force_authenticate(self.coach)
        res = self.coach_client.post('/api/locations/', {'name': 'Roxbury Park', 'address': '471 S Roxbury Dr'}, format='json')
        self.park = res.data['id']
        # A parent who plays too, so they can sign themselves up.
        self.parent = User.objects.create_user('parent@example.com', 'pw-12345678', is_parent=True, is_player=True, first_name='Pat')
        self.kid = User.objects.create_user(type='youth', first_name='Kim', birth_date=date(2014, 6, 1))
        self.no_birthday = User.objects.create_user(type='youth', first_name='Lee')
        for kid in (self.kid, self.no_birthday):
            Link.objects.create(manager=self.parent, member=kid, updated_at=timezone.now(), version=0)
        self.client = APIClient()
        self.client.force_authenticate(self.parent)

    def add_event(self, **fields):
        body = {'title': 'Skills Clinic', 'date': '2099-06-15', 'start': 840, 'end': 960, 'locationId': self.park} | fields
        res = self.coach_client.post('/api/events/', body, format='json')
        self.assertEqual(res.status_code, 201, res.data)
        return res.data

    def sign_up(self, event, person, expect=201, **extra):
        res = self.client.post(f'/api/events/{event["id"]}/signups/', {'personId': person.id} | extra, format='json')
        self.assertEqual(res.status_code, expect, res.data)
        return res.data

    def series(self, signup, **fields):
        """Adds a clinic every day from June 15 to 17, 2099, and returns its events, soonest first."""
        self.add_event(repeat={'every': 'day', 'until': '2099-06-17', 'signup': signup}, **fields)
        return [CoachEvent.objects.get(pk=e['id']).to_json() for e in self.coach_client.get('/api/events/?start=2099-06-01').data]

    def test_price(self):
        # In cents, for each date of a series; left off, none is shown.
        events = self.series('all', price=2550)
        self.assertEqual([(e['price'], e['showFree']) for e in events], [(2550, False)] * 3)
        self.assertEqual(self.add_event(date='2099-07-01')['price'], None)
        for bad in (-1, 10_000_001, 25.5, '25', True):
            res = self.coach_client.post('/api/events/', {
                'title': 'Clinic', 'date': '2099-07-01', 'start': 840, 'end': 960, 'locationId': self.park, 'price': bad,
            }, format='json')
            self.assertIn('The price must be', res.data['error'])
        # "Free" only counts with a price of 0.
        self.assertEqual(self.add_event(date='2099-07-02', price=0, showFree=True)['showFree'], True)
        self.assertEqual(self.add_event(date='2099-07-03', price=500, showFree=True)['showFree'], False)
        # Changing all of a series changes each date's price.
        res = self.coach_client.put(f'/api/events/{events[0]["id"]}/', {
            'title': 'Clinic', 'date': '2099-06-15', 'start': 840, 'end': 960, 'locationId': events[0]['locationId'],
            'price': 3000, 'apply': 'all',
        }, format='json')
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual([e.price for e in CoachEvent.objects.filter(series_id=events[0]['series']['id'])], [3000] * 3)

    def test_a_series_people_sign_up_for_date_by_date(self):
        events = self.series('each', slug='clinic', capacity=1)
        self.assertEqual([e['date'] for e in events], ['2099-06-15', '2099-06-16', '2099-06-17'])
        # The link name stays with the first.
        self.assertEqual([e['slug'] for e in events], ['clinic', None, None])
        page = self.sign_up(events[1], self.kid)
        self.assertEqual([d['date'] for d in page['seriesDates']], ['2099-06-15', '2099-06-16', '2099-06-17'])
        self.assertEqual([CoachEvent.objects.get(pk=e['id']).signups.count() for e in events], [0, 1, 0])

    def test_a_series_people_sign_up_for_at_once(self):
        events = self.series('all', capacity=1)
        self.sign_up(events[1], self.kid)
        # Every date, and the series is then full.
        self.assertEqual([CoachEvent.objects.get(pk=e['id']).signups.count() for e in events], [1, 1, 1])
        self.assertEqual(self.sign_up(events[0], self.no_birthday, expect=400, confirmAge=True)['error'], 'This series is full.')
        # Canceling a spot cancels it on every date.
        signup = CoachEvent.objects.get(pk=events[2]['id']).signups.get()
        self.assertEqual(self.client.delete(f'/api/events/{events[2]["id"]}/signups/{signup.id}/').status_code, 204)
        self.assertEqual([CoachEvent.objects.get(pk=e['id']).signups.count() for e in events], [0, 0, 0])
        self.assertEqual(CanceledSignup.objects.count(), 3)
        # Once its first date starts, it's closed.
        CoachEvent.objects.filter(pk=events[0]['id']).update(date=timezone.localdate() - timedelta(days=1))
        self.assertEqual(self.sign_up(events[1], self.kid, expect=400)['error'], 'Sign-ups closed when this series started.')

    def test_changing_and_cancelling_a_series(self):
        events = self.series('each')
        self.sign_up(events[2], self.kid)
        # The ones after the second: an hour later, as a series of their own.
        body = {'title': 'Late Clinic', 'date': '2099-06-16', 'start': 900, 'end': 1020, 'locationId': self.park, 'apply': 'following'}
        res = self.coach_client.put(f'/api/events/{events[1]["id"]}/', body, format='json')
        self.assertEqual(res.status_code, 200, res.data)
        found = list(CoachEvent.objects.order_by('date'))
        self.assertEqual([(e.title, e.start) for e in found], [('Skills Clinic', 840), ('Late Clinic', 900), ('Late Clinic', 900)])
        self.assertNotEqual(found[0].series_id, found[1].series_id)
        # Kim's family is told the time changed, about the date she's going to.
        [changed] = Notification.objects.filter(user=self.parent)
        self.assertEqual((changed.kind, changed.coach_event_id), ('event_changed', found[2].id))
        # Deleting all of the new series removes the one nobody signed up for, and cancels the other, telling the family.
        self.assertEqual(self.coach_client.delete(f'/api/events/{found[1].id}/?apply=all').status_code, 204)
        self.assertEqual([(e.date.day, e.canceled) for e in CoachEvent.objects.order_by('date')], [(15, False), (17, True)])
        self.assertEqual([n.kind for n in Notification.objects.filter(user=self.parent)], ['event_canceled', 'event_changed'])

    def test_extending_a_series_or_ending_it_early(self):
        events = self.series('all')
        self.sign_up(events[0], self.kid)
        url = f'/api/event-series/{events[0]["series"]["id"]}/'
        # Two more days, with Kim going, as signed up for the whole series.
        self.assertEqual(self.coach_client.put(url, {'until': '2099-06-19'}, format='json').status_code, 204)
        self.assertEqual([e.signups.count() for e in CoachEvent.objects.order_by('date')], [1] * 5)
        # Ending it after the 16th cancels the rest, since Kim was going.
        self.assertEqual(self.coach_client.put(url, {'until': '2099-06-16'}, format='json').status_code, 204)
        self.assertEqual([e.canceled for e in CoachEvent.objects.order_by('date')], [False, False, True, True, True])
        self.assertEqual(self.client.put(url, {'until': '2099-06-20'}, format='json').status_code, 404)

    def test_link_name_gives_the_event_its_own_address(self):
        event = self.add_event(slug=' Summer-Camp_2099 ')
        self.assertEqual(event['slug'], 'summer-camp_2099')
        self.assertEqual(event['signupUrl'], 'https://web.example.com/event/summer-camp_2099')
        page = self.client.get('/api/events/link/SUMMER-CAMP_2099/')
        self.assertEqual((page.status_code, page.data['id']), (200, event['id']))
        # Anyone can see it, and the old address still works.
        self.assertEqual(APIClient().get('/api/events/link/summer-camp_2099/').status_code, 200)
        self.assertEqual(self.client.get(f'/api/events/{event["id"]}/page/').status_code, 200)
        self.assertEqual(self.client.get('/api/events/link/nope/').status_code, 404)

    def test_link_names_are_unique_across_coaches_and_follow_the_username_rules(self):
        event = self.add_event(slug='summer-camp')
        other = User.objects.create_user('c2@example.com', 'pw-12345678', is_coach=True)
        other_client = APIClient()
        other_client.force_authenticate(other)
        gym = other_client.post('/api/locations/', {'name': 'Gym'}, format='json').data['id']
        body = {'title': 'Camp', 'date': '2099-06-15', 'start': 840, 'end': 960, 'locationId': gym}
        res = other_client.post('/api/events/', body | {'slug': 'Summer-Camp'}, format='json')
        self.assertEqual(res.status_code, 400)
        self.assertIn('taken', res.data['error'])
        for bad in ['summer camp', 'ab', 'camp!', 'x' * 31]:
            res = other_client.post('/api/events/', body | {'slug': bad}, format='json')
            self.assertIn('no spaces', res.data['error'], bad)
        # Saving an event keeps its own link name; leaving the field off keeps it, and blank clears it.
        edit = {'title': 'Skills Clinic', 'date': '2099-06-15', 'start': 840, 'end': 960, 'locationId': self.park}
        url = f'/api/events/{event["id"]}/'
        self.assertEqual(self.coach_client.put(url, edit | {'slug': 'summer-camp'}, format='json').data['slug'], 'summer-camp')
        self.assertEqual(self.coach_client.put(url, edit, format='json').data['slug'], 'summer-camp')
        res = self.coach_client.put(url, edit | {'slug': ''}, format='json')
        self.assertEqual((res.data['slug'], res.data['signupUrl']), (None, f'https://web.example.com/events/{event["id"]}'))

    def test_spots_and_status(self):
        event = self.add_event(capacity=3, reserved=1)
        self.assertEqual((event['available'], event['status']), (2, 'open'))
        self.assertEqual(event['signupUrl'], f'https://web.example.com/events/{event["id"]}')
        self.sign_up(event, self.parent)
        page = self.sign_up(event, self.no_birthday, confirmAge=True)
        self.assertEqual((page['taken'], page['available'], page['status']), (2, 0, 'full'))
        self.sign_up(event, self.kid, expect=400)
        # The coach sees who's coming.
        mine = self.coach_client.get('/api/events/?start=2099-06-15&end=2099-06-15').data[0]
        self.assertEqual([s['name'] for s in mine['signups']], ['Pat', 'Lee'])

    def test_no_limit_is_always_open(self):
        event = self.add_event()
        self.assertEqual((event['capacity'], event['available'], event['status']), (None, None, 'open'))

    def test_bad_numbers_are_refused(self):
        for fields in [{'capacity': -1}, {'capacity': 2, 'reserved': 3}, {'minAge': 15, 'maxAge': 12}, {'capacity': '5'}]:
            body = {'title': 'X', 'date': '2099-06-15', 'start': 840, 'end': 960, 'locationId': self.park} | fields
            self.assertEqual(self.coach_client.post('/api/events/', body, format='json').status_code, 400, fields)

    def test_ages(self):
        # Kim turns 85 in 2099, so an event for 12 to 14 that year doesn't fit.
        event = self.add_event(minAge=12, maxAge=14)
        self.assertIn('is for ages 12 to 14', self.sign_up(event, self.kid, expect=400)['error'])
        kids_event = self.add_event(date='2027-01-10', minAge=12, maxAge=14)
        self.sign_up(kids_event, self.kid)
        # Without a date of birth, the age has to be confirmed.
        self.sign_up(kids_event, self.no_birthday, expect=400)
        self.sign_up(kids_event, self.no_birthday, confirmAge=True)

    def test_my_schedule_has_my_events_and_my_childrens(self):
        clinic = self.add_event()
        camp = self.add_event(title='Camp', date='2099-06-14')
        self.add_event(title='Nobody going', date='2099-06-13')
        self.sign_up(clinic, self.kid)
        self.sign_up(clinic, self.parent)
        self.sign_up(camp, self.no_birthday)
        mine = self.client.get('/api/schedule/?start=2099-06-01&end=2099-06-30').data['events']
        self.assertEqual([e['title'] for e in mine], ['Camp', 'Skills Clinic'])
        self.assertEqual([p['name'] for p in mine[1]['people']], ['Pat', 'Kim'])
        self.assertTrue(mine[1]['people'][0]['isYou'])
        self.assertEqual(mine[1]['coachName'], 'Cam')
        # Kim sees only her own.
        kim = APIClient()
        kim.force_authenticate(self.kid)
        self.assertEqual([e['title'] for e in kim.get('/api/schedule/?start=2099-06-01&end=2099-06-30').data['events']], ['Skills Clinic'])
        # A coach of the child doesn't see it on their own schedule.
        coach_team(self.coach, self.kid)
        self.assertEqual(self.coach_client.get('/api/schedule/?start=2099-06-01&end=2099-06-30').data['events'], [])

    def test_my_schedule_has_my_teams_events(self):
        team = Team.objects.create(name='Westside', created_by=self.coach)
        TeamStaff.objects.create(team=team, user=self.coach, role='head_coach')
        TeamMember.objects.create(team=team, player=self.kid)
        other = Team.objects.create(name='Eastside', created_by=self.coach)
        TeamEvent.objects.create(team=team, kind='practice', date=date(2099, 6, 2), start=1020, end=1110, location_name='Lincoln Gym')
        TeamEvent.objects.create(team=team, kind='game', opponent='Lions', date=date(2099, 6, 9), start=600, end=720, canceled=True)
        TeamEvent.objects.create(team=other, kind='practice', date=date(2099, 6, 3), start=1020, end=1110)
        mine = self.client.get('/api/schedule/?start=2099-06-01&end=2099-06-30').data['teamEvents']
        self.assertEqual([(e['team']['name'], e['kind'], e['canceled']) for e in mine], [('Westside', 'practice', False), ('Westside', 'game', True)])
        self.assertEqual([p['name'] for p in mine[0]['people']], ['Kim'])
        self.assertFalse(mine[0]['youRun'])
        # Its coach sees it too, as a team they run.
        coaching = self.coach_client.get('/api/schedule/?start=2099-06-01&end=2099-06-30').data['teamEvents']
        self.assertEqual([(e['people'], e['youRun']) for e in coaching[:1]], [([], True)])
        # Once Kim leaves the team, it's off her family's calendar.
        TeamMember.objects.filter(player=self.kid).update(left_at=timezone.now())
        self.assertEqual(self.client.get('/api/schedule/?start=2099-06-01&end=2099-06-30').data['teamEvents'], [])

    def test_a_coach_who_is_a_parent_sees_their_familys_calendar(self):
        self.parent.is_coach = True
        self.parent.save()
        team = Team.objects.create(name='Westside', created_by=self.coach)
        TeamStaff.objects.create(team=team, user=self.coach, role='head_coach')
        TeamMember.objects.create(team=team, player=self.kid)
        TeamEvent.objects.create(team=team, kind='practice', date=date(2099, 6, 2), start=1020, end=1110)
        self.sign_up(self.add_event(date='2099-06-02', start=900, end=960), self.kid)
        self.client.put('/api/coach-schedule/dates/2099-06-02/', {'ranges': [[840, 1200]]}, format='json')
        day = self.client.get('/api/coach-schedule/calendar/?start=2099-06-02&days=1').data['days'][0]
        self.assertEqual([(e['team']['name'], e['youRun'], [p['name'] for p in e['people']]) for e in day['teamEvents']],
                         [('Westside', False, ['Kim'])])
        self.assertEqual([(e['title'], e['coachName'], [p['name'] for p in e['people']]) for e in day['signedUp']],
                         [('Skills Clinic', 'Cam', ['Kim'])])
        self.assertEqual(day['signedUp'][0]['scheduleTimes'], {'start': 900, 'end': 960, 'day': 1, 'days': 1})
        # They're on the calendar to see, but the parent's hours stay open.
        self.assertEqual(day['ranges'], [[840, 1200]])

    def test_only_yourself_or_your_players(self):
        event = self.add_event()
        stranger = User.objects.create_user(type='youth', first_name='Sam')
        res = self.client.post(f'/api/events/{event["id"]}/signups/', {'personId': stranger.id}, format='json')
        self.assertEqual(res.status_code, 403)
        self.sign_up(event, self.parent)
        self.sign_up(event, self.parent, expect=400)

    def test_page_shows_who_you_can_sign_up(self):
        event = self.add_event(capacity=10)
        self.sign_up(event, self.kid)
        page = self.client.get(f'/api/events/{event["id"]}/page/').data
        self.assertEqual((page['coachName'], page['locationAddress']), ('Cam', '471 S Roxbury Dr'))
        self.assertEqual([(p['name'], p['signupId'] is not None) for p in page['people']], [('Pat', False), ('Kim', True), ('Lee', False)])
        self.assertNotIn('signups', page)
        # Its coach sees everyone who's signed up, family or not.
        page = self.coach_client.get(f'/api/events/{event["id"]}/page/').data
        self.assertEqual(([s['name'] for s in page['signups']], page['youRun']), (['Kim'], True))
        # Logged out, the event still shows, without the people.
        page = APIClient().get(f'/api/events/{event["id"]}/page/').data
        self.assertEqual((page['title'], 'people' in page, 'signups' in page), ('Skills Clinic', False, False))

    def test_youth_sign_up_themselves_once_a_parent_lets_them(self):
        event = self.add_event()
        kid = APIClient()
        kid.force_authenticate(self.kid)
        page = kid.get(f'/api/events/{event["id"]}/page/').data
        self.assertEqual([(p['name'], p['askParent']) for p in page['people']], [('Kim', True)])
        res = kid.post(f'/api/events/{event["id"]}/signups/', {'personId': self.kid.id}, format='json')
        self.assertEqual((res.status_code, res.data['error']), (403, 'Ask a parent to sign you up.'))
        signup_id = next(p['signupId'] for p in self.sign_up(event, self.kid)['people'] if p['id'] == self.kid.id)
        self.assertEqual(kid.delete(f'/api/events/{event["id"]}/signups/{signup_id}/').status_code, 403)

        def sync(client, value, updated_at):
            record = {'id': self.kid.id, 'type': 'youth', 'firstName': 'Kim', 'canRsvp': value, 'updatedAt': updated_at}
            return client.post('/api/sync/', {'cursor': 0, 'changes': {'users': [record]}}, format='json').data['rejected']

        # Not the youth, or their coach: only their parents.
        self.assertEqual(sync(kid, True, 2_000_000_000_000)[0]['reason'], 'Ask a parent to let you sign up and RSVP yourself.')
        coach_team(self.coach, self.kid)
        self.assertTrue(sync(self.coach_client, True, 2_000_000_000_001))
        self.assertEqual(sync(self.client, True, 2_000_000_000_002), [])
        self.kid.refresh_from_db()
        self.assertTrue(self.kid.can_rsvp)
        kid.force_authenticate(self.kid)
        self.assertEqual(kid.delete(f'/api/events/{event["id"]}/signups/{signup_id}/').status_code, 204)
        self.assertEqual(kid.post(f'/api/events/{event["id"]}/signups/', {'personId': self.kid.id}, format='json').status_code, 201)

    def test_only_players_sign_themselves_up(self):
        event = self.add_event()
        mom = User.objects.create_user('mom@example.com', 'pw-12345678', is_parent=True, first_name='Mo')
        Link.objects.create(manager=mom, member=self.kid, updated_at=timezone.now(), version=0)
        client = APIClient()
        for person in (mom, self.coach):
            client.force_authenticate(person)
            res = client.post(f'/api/events/{event["id"]}/signups/', {'personId': person.id}, format='json')
            self.assertEqual(res.status_code, 403)
            self.assertIn('Only players can sign up', res.data['error'])
        # A parent who doesn't play still signs up their children.
        client.force_authenticate(mom)
        self.assertEqual([p['name'] for p in client.get(f'/api/events/{event["id"]}/page/').data['people']], ['Kim'])
        self.assertEqual(client.post(f'/api/events/{event["id"]}/signups/', {'personId': self.kid.id}, format='json').status_code, 201)

    def test_coaches_cant_sign_up_the_youth_they_coach(self):
        event = self.add_event()
        their_coach = User.objects.create_user('c2@example.com', 'pw-12345678', is_coach=True, first_name='Jo')
        coach_team(their_coach, self.kid)
        client = APIClient()
        client.force_authenticate(their_coach)
        page = client.get(f'/api/events/{event["id"]}/page/').data
        self.assertEqual(page['people'], [])
        res = client.post(f'/api/events/{event["id"]}/signups/', {'personId': self.kid.id}, format='json')
        self.assertEqual(res.status_code, 403)
        self.assertEqual(res.data['error'], 'You can only sign up yourself or your children.')

    def test_cancelling(self):
        event = self.add_event()
        signup_id = next(p['signupId'] for p in self.sign_up(event, self.kid)['people'] if p['id'] == self.kid.id)
        stranger = APIClient()
        stranger.force_authenticate(User.objects.create_user('x@example.com', 'pw-12345678'))
        self.assertEqual(stranger.delete(f'/api/events/{event["id"]}/signups/{signup_id}/').status_code, 404)
        self.assertEqual(self.coach_client.delete(f'/api/events/{event["id"]}/signups/{signup_id}/').status_code, 204)

    def test_marking_paid(self):
        events = self.series('all', price=2500)
        page = self.sign_up(events[0], self.kid)
        signup = next(p['signupId'] for p in page['people'] if p['id'] == self.kid.id)
        url = f'/api/events/{events[0]["id"]}/signups/{signup}/'
        # Only whoever runs it marks who has paid.
        self.assertEqual(self.client.put(url, {'paid': True}, format='json').status_code, 403)
        self.assertEqual(self.coach_client.put(url, {'paid': 'yes'}, format='json').status_code, 400)
        self.assertTrue(self.coach_client.put(url, {'paid': True}, format='json').data['paid'])
        # Each date of a series is marked on its own.
        mine = self.coach_client.get('/api/events/?start=2099-06-01').data
        self.assertEqual([[s['paid'] for s in e['signups']] for e in mine], [[True], [False], [False]])
        # The family sees it on the event page and their calendar.
        paid = {p['id']: p['paid'] for p in self.client.get(f'/api/events/{events[0]["id"]}/page/').data['people']}
        self.assertEqual((paid[self.kid.id], paid[self.parent.id]), (True, None))
        schedule = self.client.get('/api/schedule/?start=2099-06-01&end=2099-06-30').data['events']
        self.assertEqual([e['people'][0]['paid'] for e in schedule], [True, False, False])
        # Canceling keeps whether they had paid, for refunds.
        self.coach_client.delete(url)
        mine = self.coach_client.get('/api/events/?start=2099-06-01').data
        self.assertEqual([e['cancellations'][0]['paid'] for e in mine], [True, False, False])

    def test_canceled_signups_are_kept_for_the_coach_who_is_told(self):
        event = self.add_event()
        page = self.sign_up(event, self.kid)
        signup = next(p['signupId'] for p in page['people'] if p['id'] == self.kid.id)
        res = self.client.delete(f'/api/events/{event["id"]}/signups/{signup}/')
        self.assertEqual(res.status_code, 204)
        mine = self.coach_client.get('/api/events/').data[0]
        self.assertEqual(mine['signups'], [])
        [canceled] = mine['cancellations']
        self.assertEqual((canceled['name'], canceled['canceledBy'], canceled['removed'], canceled['byYou']), ('Kim', 'Pat', False, False))
        self.assertLessEqual(canceled['signedUpAt'], canceled['canceledAt'])
        note = Notification.objects.get(user=self.coach)
        self.assertEqual(note.kind, 'event_signup_canceled')
        self.assertEqual(note.to_json()['canceledSignup']['name'], 'Kim')
        # The coach removing someone is kept too, but they aren't told about their own change.
        page = self.sign_up(event, self.kid)
        signup = next(p['signupId'] for p in page['people'] if p['id'] == self.kid.id)
        self.coach_client.delete(f'/api/events/{event["id"]}/signups/{signup}/')
        mine = self.coach_client.get('/api/events/').data[0]
        self.assertEqual([(c['removed'], c['byYou']) for c in mine['cancellations']], [(True, True), (False, False)])
        self.assertEqual(Notification.objects.filter(user=self.coach).count(), 1)
        # Families don't see the list.
        self.assertNotIn('cancellations', self.client.get(f'/api/events/{event["id"]}/page/').data)

    def test_an_event_people_signed_up_for_is_canceled_not_deleted(self):
        empty = self.add_event(title='Nobody came')
        self.assertTrue(self.coach_client.get('/api/events/').data[0]['canDelete'])
        self.assertEqual(self.coach_client.delete(f'/api/events/{empty["id"]}/').status_code, 204)

        event = self.add_event()
        self.sign_up(event, self.kid)
        self.assertEqual(self.coach_client.delete(f'/api/events/{event["id"]}/').status_code, 409)
        res = self.coach_client.post(f'/api/events/{event["id"]}/cancel/')
        self.assertEqual((res.status_code, res.data['status'], res.data['canceled']), (200, 'canceled', True))
        self.assertEqual([s['name'] for s in res.data['signups']], ['Kim'])
        self.assertEqual(self.coach_client.post(f'/api/events/{event["id"]}/cancel/').status_code, 400)
        # Kim's parent is told, it can't be changed or signed up for, and it's on their calendar, marked canceled.
        self.assertEqual(list(Notification.objects.filter(user=self.parent).values_list('kind', flat=True)), ['event_canceled'])
        edit = {'title': 'X', 'date': '2099-06-15', 'start': 840, 'end': 960, 'locationId': self.park}
        self.assertEqual(self.coach_client.put(f'/api/events/{event["id"]}/', edit, format='json').status_code, 400)
        self.assertIn('canceled', self.sign_up(event, self.parent, expect=400)['error'])
        mine = self.client.get('/api/schedule/?start=2099-06-15&end=2099-06-15').data['events']
        self.assertEqual([(e['title'], e['canceled']) for e in mine], [('Skills Clinic', True)])
        # Canceled lists.
        self.assertEqual([e['id'] for e in self.coach_client.get('/api/events/?when=canceled').data], [event['id']])
        self.assertEqual([e['id'] for e in self.coach_client.get('/api/events/').data], [event['id']])
        self.assertEqual(self.client.get('/api/schedule/?canceled=1').data['events'], [])  # 2099 is too far off
        # Its time is free again.
        day = self.coach_client.get('/api/coach-schedule/calendar/?start=2099-06-15&days=1').data['days'][0]
        self.assertEqual([e['canceled'] for e in day['events']], [True])

        res = self.coach_client.post(f'/api/events/{event["id"]}/restore/')
        self.assertEqual((res.status_code, res.data['status']), (200, 'open'))
        self.assertEqual(
            list(Notification.objects.filter(user=self.parent).values_list('kind', flat=True)), ['event_restored', 'event_canceled']
        )

    def test_canceled_list_for_families(self):
        soon = (timezone.localdate() + timedelta(days=5)).isoformat()
        event = self.add_event(date=soon)
        self.sign_up(event, self.kid)
        self.add_event(date=soon, title='Still on')
        self.coach_client.post(f'/api/events/{event["id"]}/cancel/')
        found = self.client.get('/api/schedule/?canceled=1').data
        self.assertEqual([e['id'] for e in found['events']], [event['id']])

    def test_past_events_are_closed(self):
        event = self.add_event(date='2020-01-01')
        self.assertEqual(self.sign_up(event, self.parent, expect=400)['error'], 'Sign-ups closed when this event started.')


class CholHaMoedTests(TestCase):
    def setUp(self):
        self.coach = User.objects.create_user('coach@example.com', 'pw-12345678', is_coach=True)
        self.client = APIClient()
        self.client.force_authenticate(self.coach)
        self.client.put('/api/coach-schedule/', {'weekly': {str(d): [[540, 1020]] for d in range(7)}}, format='json')

    def off(self, *keys):
        res = self.client.put('/api/coach-schedule/', {'daysOff': list(keys)}, format='json')
        self.assertEqual(res.status_code, 200, res.data)
        return res.data['daysOff']

    def available(self, iso):
        return bool(self.client.get(f'/api/coach-schedule/calendar/?start={iso}&days=1').data['days'][0]['ranges'])

    def test_yom_tov_only_or_with_chol_hamoed(self):
        self.off('passover')
        self.assertFalse(self.available('2025-04-13'))
        self.assertTrue(self.available('2025-04-15'))
        self.off('passover', 'passover_chol_hamoed')
        self.assertFalse(self.available('2025-04-15'))

    def test_chol_hamoed_only_goes_with_its_festival(self):
        self.assertEqual(self.off('passover_chol_hamoed', 'sukkot_chol_hamoed', 'sukkot'), ['sukkot', 'sukkot_chol_hamoed'])

    def test_holiday_list_says_what_chol_hamoed_goes_with(self):
        res = {h['key']: h for h in self.client.get('/api/coach-schedule/holidays/?year=2025').data}
        self.assertEqual(res['passover_chol_hamoed']['partOf'], 'passover')
        self.assertEqual(res['sukkot_chol_hamoed']['partOf'], 'sukkot')
        self.assertIsNone(res['passover']['partOf'])
