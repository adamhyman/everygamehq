import io
import json
import urllib.error
from unittest import mock

from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from accounts.models import User
from organizations.models import Organization, OrganizationStaff

from .models import CoachLocation


def google_answer(found):
    """What urlopen gives back for one of Google's answers."""
    answer = mock.MagicMock()
    answer.__enter__.side_effect = lambda: io.BytesIO(json.dumps(found).encode())
    return answer


PREDICTION = {
    'placePrediction': {
        'placeId': 'ChIJroxbury',
        'text': {'text': 'Roxbury Park, South Roxbury Drive, Beverly Hills, CA, USA'},
        'structuredFormat': {'mainText': {'text': 'Roxbury Park'}, 'secondaryText': {'text': 'South Roxbury Drive, Beverly Hills, CA, USA'}},
    }
}


class AddressSuggestionTests(TestCase):
    def setUp(self):
        self.coach = User.objects.create_user('coach@example.com', 'pw-12345678', is_coach=True)
        self.client = APIClient()
        self.client.force_authenticate(self.coach)

    def asked(self, **params):
        """What Google was asked for, for suggestions with these params."""
        with mock.patch('urllib.request.urlopen', return_value=google_answer({'suggestions': []})) as urlopen:
            self.client.get('/api/places/autocomplete/', {'input': 'Roxbury Park', **params})
        return json.loads(urlopen.call_args.args[0].data)

    def test_none_without_a_key(self):
        with mock.patch('urllib.request.urlopen') as urlopen:
            res = self.client.get('/api/places/autocomplete/', {'input': 'Roxbury Park'})
            self.assertEqual(res.data, {'available': False, 'suggestions': []})
            self.assertEqual(self.client.get('/api/places/ChIJroxbury/').status_code, 404)
        urlopen.assert_not_called()

    @override_settings(GOOGLE_MAPS_API_KEY='test-key')
    def test_suggestions_then_the_address_picked(self):
        with mock.patch('urllib.request.urlopen', return_value=google_answer({'suggestions': [PREDICTION, {'queryPrediction': {}}]})) as urlopen:
            res = self.client.get('/api/places/autocomplete/', {'input': 'Roxbury Park', 'session': 'abc-123'})
            request = urlopen.call_args.args[0]
        self.assertEqual(res.data['suggestions'], [{
            'placeId': 'ChIJroxbury',
            'text': 'Roxbury Park, South Roxbury Drive, Beverly Hills, CA, USA',
            'main': 'Roxbury Park',
            'secondary': 'South Roxbury Drive, Beverly Hills, CA, USA',
        }])
        self.assertEqual(json.loads(request.data), {'input': 'Roxbury Park', 'languageCode': 'en', 'sessionToken': 'abc-123'})
        self.assertEqual(request.headers['X-goog-api-key'], 'test-key')

        details = {'formattedAddress': '471 S Roxbury Dr, Beverly Hills, CA 90212, USA', 'location': {'latitude': 34.06, 'longitude': -118.41}}
        with mock.patch('urllib.request.urlopen', return_value=google_answer(details)) as urlopen:
            res = self.client.get('/api/places/ChIJroxbury/', {'session': 'abc-123'})
            request = urlopen.call_args.args[0]
        self.assertEqual(res.data, {'address': '471 S Roxbury Dr, Beverly Hills, CA 90212, USA', 'latitude': 34.06, 'longitude': -118.41})
        # The same session, so Google bills the typing and the pick as one lookup.
        self.assertEqual(request.full_url, 'https://places.googleapis.com/v1/places/ChIJroxbury?sessionToken=abc-123')
        self.assertEqual(request.headers['X-goog-fieldmask'], 'formattedAddress,location')

    @override_settings(GOOGLE_MAPS_API_KEY='test-key')
    def test_short_input_bad_tokens_and_failures(self):
        with mock.patch('urllib.request.urlopen') as urlopen:
            self.assertEqual(self.client.get('/api/places/autocomplete/', {'input': 'Ro'}).data['suggestions'], [])
            self.assertEqual(self.client.get('/api/places/not a place!/').status_code, 404)
        urlopen.assert_not_called()
        refused = urllib.error.HTTPError('https://places.googleapis.com', 403, 'Forbidden', {}, io.BytesIO(b'{}'))
        with mock.patch('urllib.request.urlopen', side_effect=refused):
            res = self.client.get('/api/places/autocomplete/', {'input': 'Roxbury Park', 'session': 'bad token!'})
            self.assertEqual(res.data, {'available': True, 'suggestions': []})
            res = self.client.get('/api/places/ChIJroxbury/')
            self.assertEqual((res.status_code, res.data['error']), (502, "Couldn't get that address from Google Maps. Type it in instead."))
        self.assertEqual(APIClient().get('/api/places/autocomplete/', {'input': 'Roxbury'}).status_code, 401)

    @override_settings(GOOGLE_MAPS_API_KEY='test-key')
    def test_near_their_latest_location_or_in_their_country(self):
        # With no location on the map, their browser's country.
        self.assertEqual(self.asked(region='US').get('regionCode'), 'us')
        self.assertNotIn('regionCode', self.asked(region='USA'))
        CoachLocation.objects.create(coach=self.coach, name='Typed', address='1 Main St')
        self.assertNotIn('locationBias', self.asked())
        CoachLocation.objects.create(coach=self.coach, name='Gym', address='1 Gym Rd', latitude=34.0, longitude=-118.0)
        CoachLocation.objects.create(coach=self.coach, name='Park', address='9 Park Ave', latitude=34.1, longitude=-118.4)
        circle = self.asked(region='US')['locationBias']['circle']
        self.assertEqual((circle['center'], circle['radius']), ({'latitude': 34.1, 'longitude': -118.4}, 50000))
        # Adding one for an organization they run: near its locations.
        club = Organization.objects.create(name='Westside Hoops')
        OrganizationStaff.objects.create(organization=club, user=self.coach, role='admin')
        CoachLocation.objects.create(organization=club, name='Westside Gym', address='2 Oak St', latitude=40.7, longitude=-74.0)
        center = self.asked(organization=str(club.id))['locationBias']['circle']['center']
        self.assertEqual(center, {'latitude': 40.7, 'longitude': -74.0})
        other = Organization.objects.create(name='Other Club')
        CoachLocation.objects.create(organization=other, name='Far Gym', address='3 Elm St', latitude=51.5, longitude=-0.1)
        center = self.asked(organization=str(other.id))['locationBias']['circle']['center']
        self.assertEqual(center, {'latitude': 34.1, 'longitude': -118.4})

    def test_map_point_saved_with_the_address_it_came_with(self):
        url = '/api/locations/'
        picked = {'name': 'Roxbury Park', 'address': '471 S Roxbury Dr', 'latitude': 34.06, 'longitude': -118.41}
        location = self.client.post(url, picked, format='json').data
        found = CoachLocation.objects.get(pk=location['id'])
        self.assertEqual((found.latitude, found.longitude), (34.06, -118.41))
        # The same address kept: the map point stays.
        self.client.put(f'{url}{found.id}/', {'name': 'Roxbury', 'address': '471 S Roxbury Dr'}, format='json')
        found.refresh_from_db()
        self.assertEqual(found.latitude, 34.06)
        # Another address typed in: it's cleared.
        self.client.put(f'{url}{found.id}/', {'name': 'Roxbury', 'address': '9 Other St'}, format='json')
        found.refresh_from_db()
        self.assertIsNone(found.latitude)
        res = self.client.post(url, picked | {'latitude': 'north'}, format='json')
        self.assertEqual(res.data['error'], 'latitude and longitude must be numbers on the map.')
