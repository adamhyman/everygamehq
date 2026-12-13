import io
import json
import urllib.error
from unittest import mock

from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from accounts.models import User

from .models import CoachLocation, TravelEstimate


def google_answer(*elements):
    """What urlopen gives back for Google's route matrix: a JSON array of elements."""
    answer = mock.MagicMock()
    answer.__enter__.side_effect = lambda: io.BytesIO(json.dumps(list(elements)).encode())
    return answer


class TravelSuggestionTests(TestCase):
    def setUp(self):
        self.coach = User.objects.create_user('coach@example.com', 'pw-12345678', is_coach=True)
        self.client = APIClient()
        self.client.force_authenticate(self.coach)
        self.gym = CoachLocation.objects.create(coach=self.coach, name='Gym', address='1 Main St, Irvine')
        self.park = CoachLocation.objects.create(coach=self.coach, name='Park', address='9 Oak Ave,  IRVINE')
        CoachLocation.objects.create(coach=self.coach, name='Somewhere', address='')

    def suggestions(self):
        return self.client.get('/api/locations/travel-suggestions/').data

    def test_none_without_a_key(self):
        with mock.patch('urllib.request.urlopen') as urlopen:
            self.assertEqual(self.suggestions(), {'available': False, 'suggestions': []})
        urlopen.assert_not_called()

    @override_settings(GOOGLE_MAPS_API_KEY='test-key')
    def test_driving_time_rounded_up_and_kept(self):
        answer = google_answer({'originIndex': 0, 'destinationIndex': 0, 'status': {}, 'condition': 'ROUTE_EXISTS', 'duration': '1340s'})
        with mock.patch('urllib.request.urlopen', return_value=answer) as urlopen:
            # 1340 seconds and a quarter more is 27.9 minutes, rounded up to 30.
            self.assertEqual(self.suggestions(), {'available': True, 'suggestions': [[self.gym.id, self.park.id, 30]]})
            request = urlopen.call_args.args[0]
            self.assertEqual(request.headers['X-goog-api-key'], 'test-key')
            body = json.loads(request.data)
            # Addresses are asked about the way they're kept, and the one with no address isn't asked about.
            self.assertEqual(body['origins'], [{'waypoint': {'address': '1 main st, irvine'}}])
            self.assertEqual(body['destinations'], [{'waypoint': {'address': '9 oak ave, irvine'}}])
            self.assertEqual(body['routingPreference'], 'TRAFFIC_UNAWARE')
            # Asked once: the next time it's kept.
            self.assertEqual(self.suggestions()['suggestions'], [[self.gym.id, self.park.id, 30]])
            self.assertEqual(urlopen.call_count, 1)
        # Google's time is what's kept, so how it's rounded can change.
        self.assertEqual(TravelEstimate.objects.get().seconds, 1340)

    @override_settings(GOOGLE_MAPS_API_KEY='test-key')
    def test_no_route_is_kept_without_a_suggestion(self):
        answer = google_answer({'originIndex': 0, 'destinationIndex': 0, 'status': {}, 'condition': 'ROUTE_NOT_FOUND'})
        with mock.patch('urllib.request.urlopen', return_value=answer) as urlopen:
            self.assertEqual(self.suggestions()['suggestions'], [])
            self.assertEqual(self.suggestions()['suggestions'], [])
            self.assertEqual(urlopen.call_count, 1)
        self.assertIsNone(TravelEstimate.objects.get().seconds)

    @override_settings(GOOGLE_MAPS_API_KEY='test-key')
    def test_a_failed_request_is_asked_again(self):
        refused = urllib.error.HTTPError('https://routes.googleapis.com', 403, 'Forbidden', {}, io.BytesIO(b'{"error": "bad key"}'))
        with mock.patch('urllib.request.urlopen', side_effect=refused) as urlopen:
            self.assertEqual(self.suggestions(), {'available': True, 'suggestions': []})
            self.suggestions()
            self.assertEqual(urlopen.call_count, 2)
        self.assertFalse(TravelEstimate.objects.exists())

    @override_settings(GOOGLE_MAPS_API_KEY='test-key')
    def test_same_address_and_coaches_only(self):
        self.park.address = '1 Main St,  Irvine'
        self.park.save()
        with mock.patch('urllib.request.urlopen') as urlopen:
            self.assertEqual(self.suggestions()['suggestions'], [])
        urlopen.assert_not_called()
        parent = APIClient()
        parent.force_authenticate(User.objects.create_user('parent@example.com', 'pw-12345678', is_parent=True))
        self.assertEqual(parent.get('/api/locations/travel-suggestions/').status_code, 403)
