import shutil
from datetime import date, timedelta

from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User, link_name_taken
from accounts.tests import MEDIA_ROOT, photo_file
from leagues.models import League
from scheduling.models import CoachEvent, CoachLocation
from teams.models import Team, TeamStaff

from .models import Organization, OrganizationStaff


class OrganizationTests(TestCase):
    def setUp(self):
        self.coach = User.objects.create_user('coach@example.com', 'pw-12345678', is_coach=True, timezone='America/Denver')
        self.club = Organization.objects.create(name='Westside Hoops', slug='westside', timezone='America/Chicago')

    def test_link_names_are_shared_with_users_events_and_leagues(self):
        self.assertTrue(link_name_taken('westside'))
        self.assertFalse(link_name_taken('westside', exclude=self.club))
        league = League(organization=self.club, name='Westside Youth', slug='westside')
        with self.assertRaises(ValidationError):
            league.clean()

    def test_renamed_keeps_its_old_link_name(self):
        self.club.slug = 'westside-club'
        self.club.save()
        self.assertTrue(link_name_taken('westside'))
        self.assertFalse(link_name_taken('westside', exclude=self.club))
        self.assertEqual(list(self.club.old_links.values_list('slug', flat=True)), ['westside'])

    def test_staff(self):
        OrganizationStaff.objects.create(organization=self.club, user=self.coach, role='coach')
        self.assertTrue(self.club.is_staff(self.coach))
        self.assertFalse(self.club.is_admin(self.coach))

    def test_location_belongs_to_a_coach_or_an_organization(self):
        CoachLocation.objects.create(organization=self.club, name='Westside Gym')
        with self.assertRaises(IntegrityError):
            CoachLocation.objects.create(coach=self.coach, organization=self.club, name='Both')

    def test_event_is_in_the_organizations_time_zone(self):
        gym = CoachLocation.objects.create(organization=self.club, name='Westside Gym')
        camp = CoachEvent.objects.create(
            coach=self.coach, organization=self.club, title='Summer Camp', date=date(2027, 7, 1), start=540, end=900,
            location=gym,
        )
        self.assertEqual(camp.zone(), 'America/Chicago')
        camp.timezone = 'America/Los_Angeles'
        self.assertEqual(camp.zone(), 'America/Los_Angeles')


class PageTests(TestCase):
    def setUp(self):
        self.coach = User.objects.create_user('coach@example.com', 'pw-12345678', is_coach=True)
        self.club = Organization.objects.create(name='Westside Hoops', slug='westside')
        League.objects.create(organization=self.club, name='Westside Youth', slug='westside-youth')
        gym = CoachLocation.objects.create(organization=self.club, name='Westside Gym')
        today = timezone.localdate()
        for title, day, canceled in [
            ('Summer Camp', today + timedelta(days=7), None),
            ('Last Camp', today - timedelta(days=7), None),
            ('Canceled Clinic', today + timedelta(days=3), timezone.now()),
        ]:
            CoachEvent.objects.create(
                coach=self.coach, organization=self.club, title=title, date=day, start=540, end=900, location=gym,
                canceled_at=canceled,
            )
        self.team = Team.objects.create(name='Westside 14U', organization=self.club)
        TeamStaff.objects.create(team=self.team, user=self.coach, role='head_coach')
        Team.objects.create(name='Old Team', organization=self.club, archived_at=timezone.now())

    def test_anyone_sees_it_by_id_or_link_name(self):
        page = APIClient().get(f'/api/organizations/{self.club.id}/').data
        self.assertEqual(page['name'], 'Westside Hoops')
        self.assertEqual([league['slug'] for league in page['leagues']], ['westside-youth'])
        self.assertEqual([e['title'] for e in page['events']], ['Summer Camp'])
        self.assertEqual(page['teams'], [{'id': self.team.id, 'name': 'Westside 14U', 'sport': 'basketball', 'youCanOpen': False, 'archived': False}])
        self.assertFalse(page['youRun'])
        self.assertEqual(APIClient().get('/api/organizations/link/WestSide/').data['id'], self.club.id)

    def test_old_link_name_still_finds_it(self):
        self.club.slug = 'westside-club'
        self.club.save()
        self.assertEqual(APIClient().get('/api/organizations/link/westside/').data['slug'], 'westside-club')

    def test_missing(self):
        res = APIClient().get('/api/organizations/link/nobody/')
        self.assertEqual((res.status_code, res.data['error']), (404, 'No organization has that link.'))
        self.assertEqual(APIClient().get('/api/organizations/999/').status_code, 404)

    def test_staff_and_team_people_see_more(self):
        OrganizationStaff.objects.create(organization=self.club, user=self.coach, role='admin')
        client = APIClient()
        client.force_authenticate(self.coach)
        page = client.get(f'/api/organizations/{self.club.id}/').data
        self.assertTrue(page['youRun'])
        self.assertTrue(page['teams'][0]['youCanOpen'])


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class ManageTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user('admin@example.com', 'pw-12345678', first_name='Ann', is_parent=True)
        self.coach = User.objects.create_user('coach@example.com', 'pw-12345678', first_name='Cal', is_coach=True, username='cal')
        self.parent = User.objects.create_user('parent@example.com', 'pw-12345678', first_name='Pat', is_parent=True)
        self.club = Organization.objects.create(name='Westside Hoops')
        self.mine = OrganizationStaff.objects.create(organization=self.club, user=self.admin, role='admin')
        self.client = client_for(self.admin)
        self.url = f'/api/organizations/{self.club.id}/'

    def tearDown(self):
        shutil.rmtree(MEDIA_ROOT, ignore_errors=True)

    def test_admins_change_its_settings(self):
        res = self.client.put(self.url, {'name': 'Westside Club', 'slug': 'WestSide', 'description': 'Hoops.', 'timezone': 'America/Denver'}, format='json')
        self.assertEqual(res.data['timezone'], 'America/Denver')
        self.assertEqual((res.data['name'], res.data['slug'], res.data['description']), ('Westside Club', 'westside', 'Hoops.'))
        self.assertEqual(res.data['staff'][0]['email'], 'admin@example.com')
        self.assertEqual(self.client.put(self.url, {'slug': ''}, format='json').data['error'], 'Give the organization a link name for its page.')
        self.assertEqual(self.client.put(self.url, {'slug': 'cal'}, format='json').data['error'], 'That link name is taken.')
        self.assertEqual(client_for(self.coach).put(self.url, {'name': 'Mine'}, format='json').status_code, 403)
        self.assertEqual(APIClient().put(self.url, {'name': 'Mine'}, format='json').status_code, 403)
        self.assertNotIn('staff', APIClient().get(self.url).data)

    def test_photo(self):
        res = self.client.put(f'{self.url}photo/', {'photo': photo_file()}, format='multipart')
        self.assertTrue(res.data['photo'].startswith('/api/photos/'))
        self.assertEqual(client_for(self.coach).delete(f'{self.url}photo/').status_code, 403)
        self.assertIsNone(self.client.delete(f'{self.url}photo/').data['photo'])

    def test_staff(self):
        add = lambda identifier, role: self.client.post(f'{self.url}staff/', {'identifier': identifier, 'role': role}, format='json')
        self.assertEqual(add('parent@example.com', 'coach').data['error'], "Pat doesn't have a coach account, so they can only be an admin.")
        self.assertEqual(add('nobody@example.com', 'admin').data['error'], 'Nobody on EveryGameHQ has that email or username.')
        res = add('cal', 'coach')
        self.assertEqual(res.status_code, 201)
        notice = client_for(self.coach).get('/api/notifications/').data['notifications'][0]
        self.assertEqual(notice['kind'], 'organization_staff')
        self.assertEqual(notice['organizationStaff']['organization'], {'id': self.club.id, 'slug': None, 'name': 'Westside Hoops'})
        self.assertEqual((notice['organizationStaff']['addedBy']['firstName'], notice['organizationStaff']['role']), ('Ann', 'coach'))
        self.assertEqual(add('coach@example.com', 'admin').data['error'], 'Cal already works for Westside Hoops. Change their role instead.')
        cal = OrganizationStaff.objects.get(user=self.coach)
        # Coaches can't change the staff, but they can leave.
        self.assertEqual(client_for(self.coach).post(f'{self.url}staff/', {'identifier': 'parent@example.com', 'role': 'admin'}, format='json').status_code, 403)
        self.assertEqual(client_for(self.coach).put(f'/api/organization-staff/{self.mine.id}/', {'role': 'coach'}, format='json').status_code, 403)
        # The last admin stays.
        last = 'Westside Hoops needs an admin. Add another admin first.'
        self.assertEqual(self.client.delete(f'/api/organization-staff/{self.mine.id}/').data['error'], last)
        self.assertEqual(self.client.put(f'/api/organization-staff/{self.mine.id}/', {'role': 'coach'}, format='json').data['error'], last)
        self.assertEqual(self.client.put(f'/api/organization-staff/{cal.id}/', {'role': 'admin'}, format='json').status_code, 200)
        self.assertEqual(self.client.delete(f'/api/organization-staff/{self.mine.id}/').status_code, 200)
        self.assertFalse(self.club.is_staff(self.admin))
        # Their notification now shows their new role.
        self.assertEqual(client_for(self.coach).get('/api/notifications/').data['notifications'][0]['organizationStaff']['role'], 'admin')
        self.assertEqual(client_for(self.coach).delete(f'/api/organization-staff/{cal.id}/').data['error'], last)

    def test_admins_run_its_leagues(self):
        league = League.objects.create(organization=self.club, name='Westside Youth', slug='westside-youth')
        res = self.client.get('/api/leagues/westside-youth/')
        self.assertTrue(res.data['youRun'])
        self.assertEqual(res.data['organization'], {'id': self.club.id, 'slug': None, 'name': 'Westside Hoops'})
        self.assertEqual(self.client.put('/api/leagues/westside-youth/', {'name': 'Westside Kids'}, format='json').status_code, 200)
        self.assertFalse(client_for(self.coach).get('/api/leagues/westside-youth/').data['youRun'])
        me = self.client.get('/api/auth/me/').data
        self.assertEqual(me['leaguesRun'], [{'slug': 'westside-youth', 'name': 'Westside Kids'}])
        self.assertEqual(me['organizationsRun'], [{'id': self.club.id, 'slug': None, 'name': 'Westside Hoops'}])
        self.assertEqual(list(league.runners()), [self.admin])
        # Also one of the league's own admins: still listed once.
        league.admins.add(self.admin)
        self.assertEqual(len(self.client.get('/api/auth/me/').data['leaguesRun']), 1)
