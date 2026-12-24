import io
import json
import urllib.error
from datetime import datetime, timedelta, timezone as dt_timezone
from unittest import mock

from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from accounts.models import User

from .models import NbaDay, NbaFetch

# 8 PM Eastern on December 23.
NOW = datetime(2026, 12, 24, 1, 0, tzinfo=dt_timezone.utc)


def highlightly_answer(matches, left='95'):
    """What urlopen gives back for one of Highlightly's answers."""
    def opened():
        response = mock.MagicMock()
        response.read = io.BytesIO(json.dumps({'data': matches}).encode()).read
        response.headers = {'x-ratelimit-requests-remaining': left}
        return response

    answer = mock.MagicMock()
    answer.__enter__.side_effect = opened
    return answer


def match(id, description, score, start='2026-12-24T00:00:00.000Z'):
    return {
        'id': id, 'date': start,
        'state': {'description': description, 'score': {'current': score}},
        'homeTeam': {'id': id * 10, 'name': f'Home {id}', 'logo': f'https://example.com/{id}h.png'},
        'awayTeam': {'id': id * 10 + 1, 'name': f'Away {id}', 'logo': f'https://example.com/{id}a.png'},
    }


@override_settings(HIGHLIGHTLY_API_KEY='test-key')
class NbaGamesTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.fan = User.objects.create_user('fan@example.com', 'pw-12345678')
        self.client.force_authenticate(self.fan)

    def get(self, matches, at=NOW):
        """The games, at a time, and how many times Highlightly was asked."""
        with mock.patch('django.utils.timezone.now', return_value=at), \
                mock.patch('urllib.request.urlopen', return_value=highlightly_answer(matches)) as urlopen:
            res = self.client.get('/api/nba/games/')
        return res, urlopen.call_count

    def test_everyone_shares_one_request(self):
        live = [match(1, 'Second quarter', '50 - 48')]
        res, asked = self.get(live)
        self.assertEqual(asked, 1)
        game = res.data['games'][0]
        self.assertEqual(game['status'], 'live')
        self.assertEqual((game['home']['score'], game['away']['score']), (50, 48))
        self.assertEqual((game['home']['id'], game['away']['id']), (10, 11))
        for _ in range(3):
            self.assertEqual(self.get(live, NOW + timedelta(minutes=2))[1], 0)

    def test_fetched_again_every_3_minutes_while_playing(self):
        self.get([match(1, 'Second quarter', '50 - 48')])
        res, asked = self.get([match(1, 'Third quarter', '70 - 66')], NOW + timedelta(minutes=3))
        self.assertEqual(asked, 1)
        self.assertEqual(res.data['games'][0]['home']['score'], 70)

    def test_once_an_hour_when_nothing_is_on(self):
        later = [match(1, 'Not started', None, start='2026-12-24T03:00:00Z')]
        self.get(later)
        self.assertEqual(self.get(later, NOW + timedelta(minutes=30))[1], 0)
        self.assertEqual(self.get(later, NOW + timedelta(hours=1))[1], 1)
        # Once it's due to start, every 3 minutes again.
        self.assertEqual(self.get(later, NOW + timedelta(hours=2, minutes=3))[1], 1)

    def test_live_first_and_other_days_left_out(self):
        res, _ = self.get([
            match(1, 'Finished', '100 - 90', start='2026-12-23T19:00:00Z'),
            match(2, 'Not started', None, start='2026-12-24T03:00:00Z'),
            match(3, 'First half', '20 - 22'),
            match(4, 'Not started', None, start='2026-12-25T00:00:00Z'),
        ])
        self.assertEqual([g['id'] for g in res.data['games']], [3, 2, 1])

    def test_last_games_kept_when_highlightly_fails(self):
        self.get([match(1, 'Second quarter', '50 - 48')])
        refused = urllib.error.HTTPError('', 429, '', {'x-ratelimit-requests-remaining': '0'}, None)
        with mock.patch('django.utils.timezone.now', return_value=NOW + timedelta(minutes=5)), \
                mock.patch('urllib.request.urlopen', side_effect=refused):
            res = self.client.get('/api/nba/games/')
        self.assertEqual(res.data['games'][0]['home']['score'], 50)
        self.assertEqual(res.data['updated'], NOW)
        failed = NbaFetch.objects.first()
        self.assertEqual((failed.succeeded, failed.games, failed.requests_left), (False, None, 0))
        self.assertIn('429', failed.error)

    def test_every_fetch_is_logged_with_who_asked(self):
        other = User.objects.create_user('other@example.com', 'pw-12345678')
        live = [match(1, 'Second quarter', '50 - 48'), match(2, 'First half', '20 - 22')]
        self.get(live)
        self.get(live, NOW + timedelta(minutes=1))
        self.client.force_authenticate(other)
        self.get(live, NOW + timedelta(minutes=3))
        self.assertEqual(
            [(f.requested_by, f.at, f.succeeded, f.games, f.requests_left) for f in NbaFetch.objects.all()],
            [(other, NOW + timedelta(minutes=3), True, 2, 95), (self.fan, NOW, True, 2, 95)],
        )
        self.assertEqual(NbaDay.objects.get().fetched_by, other)

    def test_log_kept_after_the_day_is_deleted(self):
        self.get([])
        self.get([], NOW + timedelta(days=8))
        self.assertEqual(NbaDay.objects.count(), 1)
        self.assertEqual(NbaFetch.objects.count(), 2)

    def test_error_when_none_were_ever_fetched(self):
        with override_settings(HIGHLIGHTLY_API_KEY=''):
            res, asked = self.get([])
        self.assertEqual(asked, 0)
        self.assertEqual(res.status_code, 503)
