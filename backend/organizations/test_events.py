from datetime import date, timedelta

from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import Notification, User
from scheduling.feeds import calendar_text
from scheduling.models import CoachEvent, CoachLocation, CoachSchedule, EventSignup
from teams.models import TeamStaff

from .models import Organization, OrganizationStaff


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


class OrganizationEventTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user('admin@example.com', 'pw-12345678', first_name='Ann', is_parent=True)
        self.lead = User.objects.create_user('lead@example.com', 'pw-12345678', first_name='Lee', is_coach=True)
        self.helper = User.objects.create_user('helper@example.com', 'pw-12345678', first_name='Hal', is_coach=True)
        self.outsider = User.objects.create_user('out@example.com', 'pw-12345678', first_name='Oz', is_coach=True)
        self.club = Organization.objects.create(name='Westside Hoops', timezone='America/Chicago')
        OrganizationStaff.objects.create(organization=self.club, user=self.admin, role='admin')
        OrganizationStaff.objects.create(organization=self.club, user=self.lead, role='coach')
        OrganizationStaff.objects.create(organization=self.club, user=self.helper, role='coach')
        self.client = client_for(self.admin)
        self.gym = self.client.post(
            f'/api/organizations/{self.club.id}/locations/', {'name': 'Westside Gym', 'address': '1 Main St'}, format='json'
        ).data
        self.day = date.today() + timedelta(days=7)
        self.fields = {
            'title': 'Summer Camp', 'date': self.day.isoformat(), 'start': 540, 'end': 720, 'locationId': self.gym['id'],
            'coachId': self.lead.id, 'otherCoachIds': [self.helper.id], 'capacity': 20,
        }

    def add(self, **changes):
        return self.client.post(f'/api/organizations/{self.club.id}/events/', self.fields | changes, format='json')

    def test_locations_are_for_its_admins(self):
        self.assertEqual(self.gym['name'], 'Westside Gym')
        self.assertEqual(client_for(self.lead).get(f'/api/organizations/{self.club.id}/locations/').status_code, 403)
        url = f'/api/organization-locations/{self.gym["id"]}/'
        self.assertEqual(client_for(self.lead).put(url, {'name': 'Mine'}, format='json').status_code, 404)
        self.assertEqual(self.client.put(url, {'name': 'Westside Gym 2'}, format='json').data['name'], 'Westside Gym 2')
        # Any of the site's sports, more than one.
        self.assertEqual(self.gym['sports'], ['basketball'])
        res = self.client.put(url, {'name': 'Westside Gym 2', 'sports': ['karate', 'piano']}, format='json')
        self.assertEqual(res.data['sports'], ['karate', 'piano'])
        self.assertEqual(self.client.put(url, {'name': 'Westside Gym 2', 'sports': ['chess']}, format='json').data['error'], 'Choose a sport.')
        # A coach's own locations don't list it.
        self.assertEqual(client_for(self.lead).get('/api/locations/').data, [])
        self.assertEqual(self.client.delete(url).status_code, 204)
        self.assertEqual(self.client.get(f'/api/organizations/{self.club.id}/locations/').data, [])

    def test_adding_an_event(self):
        res = self.add()
        self.assertEqual(res.status_code, 201)
        event = res.data
        self.assertEqual(event['organization'], {'id': self.club.id, 'slug': None, 'name': 'Westside Hoops'})
        self.assertEqual((event['coach']['id'], [c['id'] for c in event['otherCoaches']]), (self.lead.id, [self.helper.id]))
        self.assertEqual(event['timezone'], 'America/Chicago')
        told = Notification.objects.filter(kind='organization_event_coaching').values_list('user_id', flat=True)
        self.assertEqual(sorted(told), sorted([self.lead.id, self.helper.id]))
        self.assertEqual([e['title'] for e in self.client.get(f'/api/organizations/{self.club.id}/events/').data], ['Summer Camp'])
        self.assertEqual([e['title'] for e in APIClient().get(f'/api/organizations/{self.club.id}/').data['events']], ['Summer Camp'])

    def test_who_can_work_it(self):
        self.assertEqual(self.add(coachId=self.outsider.id).data['error'], "Choose the coach running it from the organization's coaches.")
        self.assertEqual(self.add(coachId=self.admin.id).data['error'], "Choose the coach running it from the organization's coaches.")
        self.assertEqual(self.add(otherCoachIds=[self.outsider.id]).data['error'], "Choose the other coaches from the organization's coaches.")
        own = CoachLocation.objects.create(coach=self.lead, name="Lee's Gym")
        self.assertEqual(self.add(locationId=own.id).data['error'], "Choose one of the organization's locations, or add a place.")
        self.assertEqual(client_for(self.lead).post(f'/api/organizations/{self.club.id}/events/', self.fields, format='json').status_code, 403)

    def test_an_event_can_add_a_place(self):
        places = lambda: [l['name'] for l in self.client.get(f'/api/organizations/{self.club.id}/locations/').data]
        res = self.add(locationId=None, newLocation={'name': 'Eastside Field', 'address': '2 Oak St', 'sports': ['soccer', 'karate']}, sport='karate')
        self.assertEqual((res.status_code, res.data['locationName'], res.data['sport']), (201, 'Eastside Field', 'karate'))
        self.assertEqual(places(), ['Eastside Field', 'Westside Gym'])
        self.assertEqual(CoachLocation.objects.get(name='Eastside Field').organization, self.club)
        # Not the coach's own.
        self.assertEqual(client_for(self.lead).get('/api/locations/').data, [])
        # Or only for this event.
        event = self.add(locationId=None, newLocation={'name': 'City Arena', 'address': '3 Elm St', 'save': False}).data
        self.assertEqual(event['locationName'], 'City Arena')
        self.assertNotIn('City Arena', places())
        # Changing it keeps its place, but another event can't use it.
        res = self.client.put(f'/api/events/{event["id"]}/', self.fields | {'locationId': event['locationId'], 'title': 'Arena Camp'}, format='json')
        self.assertEqual((res.status_code, res.data['locationName']), (200, 'City Arena'))
        self.assertEqual(self.add(locationId=event['locationId']).status_code, 400)
        self.assertEqual(self.add(locationId=None, newLocation={'name': 'No Address'}).data['error'], "Enter the place's name and address.")

    def test_only_its_admins_change_it(self):
        event_id = self.add().data['id']
        url = f'/api/events/{event_id}/'
        self.assertEqual(client_for(self.lead).put(url, self.fields | {'title': 'Mine'}, format='json').status_code, 404)
        self.assertEqual(client_for(self.lead).post(f'{url}cancel/').status_code, 404)
        Notification.objects.all().delete()
        res = self.client.put(url, self.fields | {'title': 'Big Camp', 'otherCoachIds': [], 'coachId': self.helper.id}, format='json')
        self.assertEqual((res.data['title'], res.data['coach']['id'], res.data['otherCoaches']), ('Big Camp', self.helper.id, []))
        # Only coaches newly on it are told.
        self.assertFalse(Notification.objects.exists())
        self.client.put(url, self.fields, format='json')
        self.assertEqual(list(Notification.objects.values_list('user_id', flat=True)), [self.lead.id])
        self.assertTrue(self.client.post(f'{url}cancel/').data['canceled'])
        self.assertFalse(self.client.post(f'{url}restore/').data['canceled'])
        self.assertEqual(self.client.delete(url).status_code, 204)

    def test_it_takes_every_coachs_time(self):
        CoachSchedule.objects.create(coach=self.helper, timezone='America/Chicago', weekly={str(self.day.weekday()): [[480, 1020]]})
        event_id = self.add().data['id']
        res = client_for(self.helper).get(f'/api/coach-schedule/calendar/?start={self.day.isoformat()}&days=1').data['days'][0]
        self.assertEqual(res['ranges'], [[480, 540], [720, 1020]])
        self.assertEqual([e['id'] for e in res['events']], [event_id])
        self.assertEqual([e['id'] for e in client_for(self.helper).get('/api/events/').data], [event_id])
        self.assertIn('Summer Camp', calendar_text(self.lead))
        self.assertIn('Summer Camp', calendar_text(self.helper))
        self.assertNotIn('Summer Camp', calendar_text(self.admin))

    def test_coaches_working_it_see_whos_signed_up(self):
        event = CoachEvent.objects.get(pk=self.add().data['id'])
        player = User.objects.create_user('player@example.com', 'pw-12345678', first_name='Pia')
        signup = EventSignup.objects.create(event=event, person=player, signed_up_by=player)
        for who in (self.helper, self.admin):
            page = client_for(who).get(f'/api/events/{event.id}/page/').data
            self.assertEqual([s['id'] for s in page['signups']], [signup.id])
        self.assertTrue(client_for(self.admin).get(f'/api/events/{event.id}/page/').data['youRun'])
        self.assertFalse(client_for(self.helper).get(f'/api/events/{event.id}/page/').data['youRun'])
        self.assertNotIn('signups', client_for(self.outsider).get(f'/api/events/{event.id}/page/').data)
        # Its admins remove someone: they see it as removed by them, and the coaches working it see who did.
        self.assertEqual(client_for(self.admin).delete(f'/api/events/{event.id}/signups/{signup.id}/').status_code, 204)
        [removed] = client_for(self.admin).get(f'/api/events/{event.id}/page/').data['cancellations']
        self.assertEqual((removed['removed'], removed['byYou'], removed['canceledBy']), (True, True, 'Ann'))
        [removed] = client_for(self.lead).get('/api/events/').data[0]['cancellations']
        self.assertEqual((removed['removed'], removed['byYou']), (True, False))
        signup = EventSignup.objects.create(event=event, person=player, signed_up_by=player)
        # When they cancel, the lead coach and its admins are told.
        Notification.objects.all().delete()
        self.assertEqual(client_for(player).delete(f'/api/events/{event.id}/signups/{signup.id}/').status_code, 204)
        told = Notification.objects.filter(kind='event_signup_canceled').values_list('user_id', flat=True)
        self.assertEqual(sorted(told), sorted([self.lead.id, self.admin.id]))


class OrganizationTeamTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user('admin@example.com', 'pw-12345678', first_name='Ann', is_parent=True)
        self.coach = User.objects.create_user('coach@example.com', 'pw-12345678', first_name='Cal', is_coach=True)
        self.club = Organization.objects.create(name='Westside Hoops', timezone='America/Chicago')
        OrganizationStaff.objects.create(organization=self.club, user=self.admin, role='admin')
        OrganizationStaff.objects.create(organization=self.club, user=self.coach, role='coach')
        self.client = client_for(self.admin)
        self.url = f'/api/organizations/{self.club.id}/teams/'

    def test_admins_make_its_teams(self):
        self.assertEqual(self.client.post(self.url, {'name': '14U', 'headCoachId': self.admin.id}, format='json').data['error'],
                         "Choose the head coach from the organization's coaches.")
        self.assertEqual(self.client.post(self.url, {'name': '14U', 'sport': 'soccer', 'headCoachId': self.coach.id}, format='json').data['error'],
                         'Only coaches in the multi-sport beta can coach soccer teams.')
        self.assertEqual(client_for(self.coach).post(self.url, {'name': '14U', 'headCoachId': self.coach.id}, format='json').status_code, 403)
        res = self.client.post(self.url, {'name': '14U', 'headCoachId': self.coach.id}, format='json')
        self.assertEqual(res.status_code, 201)
        team = res.data['teams'][0]
        self.assertEqual((team['name'], team['youCanOpen'], team['archived']), ('14U', True, False))
        self.assertEqual(TeamStaff.objects.get(team_id=team['id']).user, self.coach)
        self.assertTrue(Notification.objects.filter(user=self.coach, kind='team_coaching', team_id=team['id']).exists())
        # Its admins run it like its head coach does.
        self.assertEqual(self.client.get(f'/api/teams/{team["id"]}/').status_code, 200)
        self.assertEqual(self.client.put(f'/api/teams/{team["id"]}/', {'name': '15U'}, format='json').status_code, 200)
        self.assertEqual([t['name'] for t in client_for(self.coach).get('/api/teams/').data], ['15U'])
