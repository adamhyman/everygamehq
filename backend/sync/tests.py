import time
from datetime import date

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.invites import accept, create_invite, find_invite
from accounts.tests import years_ago
from accounts.models import Link, Notification, User
from tracker.models import PracticeLocation, PracticeSession, Stat

from .models import next_version

# A time in milliseconds, as the app sends them: a day from now, so edits are newer than what the server made.
T = round(time.time() * 1000) + 86_400_000


def shot(client_id, player, updated_at=T, **fields):
    """A basketball shot as a phone sends it before it has synced: with a clientId, no id."""
    return {
        'clientId': client_id, 'playerId': player, 'sport': 'basketball', 'kind': 'shot', 'x': 25, 'y': 20,
        'outcome': 'made', 'date': T, 'updatedAt': updated_at,
    } | fields


class SyncTests(TestCase):
    def setUp(self):
        self.coach = User.objects.create_user('coach@example.com', 'pw-12345678', is_coach=True)
        self.other = User.objects.create_user('other@example.com', 'pw-12345678', is_coach=True)

    def client_for(self, user):
        client = APIClient()
        client.force_authenticate(user)
        return client

    def sync(self, user, changes=None, cursor=0):
        res = self.client_for(user).post('/api/sync/', {'cursor': cursor, 'changes': changes or {}}, format='json')
        self.assertEqual(res.status_code, 200, res.data)
        return res.data

    def add_player(self, user):
        """Adds a youth the way the app does, online. Returns their id."""
        res = self.client_for(user).post('/api/auth/youth/', {'firstName': 'Kid', 'lastName': 'One', 'birthDate': '2015-04-01'}, format='json')
        self.assertEqual(res.status_code, 201, res.data)
        return res.data['user']['id']

    def test_ids_are_numbers_the_server_assigns(self):
        kid = self.add_player(self.coach)
        self.assertIsInstance(kid, int)
        res = self.sync(self.coach, {'stats': [shot('a1', kid), shot('a2', self.coach.pk)]})
        self.assertEqual(res['rejected'], [])
        shots = {s['clientId']: s for s in res['changes']['stats']}
        self.assertEqual(set(shots), {'a1', 'a2'})
        self.assertTrue(all(isinstance(s['id'], int) for s in shots.values()))
        saved = Stat.objects.get(pk=shots['a1']['id'])
        self.assertEqual((saved.player_id, saved.recorded_by, saved.client_id), (kid, self.coach, 'a1'))

    def test_sending_a_sync_again_doesnt_duplicate_records(self):
        kid = self.add_player(self.coach)
        first = self.sync(self.coach, {'stats': [shot('a1', kid)]})
        again = self.sync(self.coach, {'stats': [shot('a1', kid)]})
        self.assertEqual(again['rejected'], [])
        self.assertEqual(Stat.objects.count(), 1)
        self.assertEqual(again['changes']['stats'][0]['id'], first['changes']['stats'][0]['id'])

    def test_client_ids_only_need_to_be_unique_per_user(self):
        self.sync(self.coach, {'stats': [shot('a1', self.coach.pk)]})
        self.sync(self.other, {'stats': [shot('a1', self.other.pk)]})
        self.assertEqual(Stat.objects.count(), 2)

    def test_new_records_need_a_client_id(self):
        res = self.sync(self.coach, {'stats': [shot(None, self.coach.pk), shot('x' * 65, self.coach.pk)]})
        self.assertEqual(len(res['rejected']), 2)
        self.assertEqual(Stat.objects.count(), 0)

    def test_synced_records_are_edited_by_id(self):
        cursor_res = self.sync(self.coach, {'stats': [shot('a1', self.coach.pk)]})
        shot_id = cursor_res['changes']['stats'][0]['id']
        res = self.sync(self.coach, {'stats': [shot(None, self.coach.pk, id=shot_id, outcome='missed', updatedAt=T + 1)]})
        self.assertEqual(res['rejected'], [])
        self.assertEqual(Stat.objects.get(pk=shot_id).outcome, 'missed')
        res = self.sync(self.coach, {'stats': [shot(None, self.coach.pk, id=999999)]})
        self.assertEqual(res['rejected'][0]['reason'], 'No record has that id.')

    def test_first_sync_returns_everything_visible(self):
        kid = self.add_player(self.coach)
        self.sync(self.coach, {'stats': [shot('a1', kid)]})
        res = self.sync(self.coach)
        self.assertEqual({u['id'] for u in res['changes']['users']}, {self.coach.pk, kid})
        self.assertEqual([l['memberId'] for l in res['changes']['links']], [kid])
        self.assertEqual([s['clientId'] for s in res['changes']['stats']], ['a1'])

    def test_cursor_returns_only_newer_changes(self):
        kid = self.add_player(self.coach)
        cursor = self.sync(self.coach, {'stats': [shot('a1', kid)]})['cursor']
        self.assertEqual(self.sync(self.coach, cursor=cursor)['changes']['stats'], [])
        self.sync(self.coach, {'stats': [shot('a2', kid)]})
        self.assertEqual([s['clientId'] for s in self.sync(self.coach, cursor=cursor)['changes']['stats']], ['a2'])

    def test_users_cant_see_or_record_for_others(self):
        kid = self.add_player(self.coach)
        self.sync(self.coach, {'stats': [shot('a1', kid)]})
        res = self.sync(self.other, {'stats': [shot('b1', kid)]})
        self.assertEqual(res['rejected'][0]['clientId'], 'b1')
        self.assertEqual(res['changes']['stats'], [])
        self.assertEqual([u['id'] for u in res['changes']['users']], [self.other.pk])

    def test_cant_change_someone_elses_record_by_its_id(self):
        kid = self.add_player(self.coach)
        shot_id = self.sync(self.coach, {'stats': [shot('a1', kid)]})['changes']['stats'][0]['id']
        res = self.sync(self.other, {'stats': [shot(None, self.other.pk, id=shot_id, updated_at=T + 1)]})
        self.assertEqual(res['rejected'][0]['reason'], 'Not allowed.')
        self.assertEqual(Stat.objects.get(pk=shot_id).player_id, kid)

    def test_users_and_links_cant_be_made_by_syncing(self):
        res = self.sync(self.coach, {
            'users': [{'clientId': 'k', 'firstName': 'Kid', 'type': 'youth', 'updatedAt': T}],
            'links': [{'clientId': 'l', 'managerId': self.coach.pk, 'memberId': self.other.pk, 'role': 'coach', 'updatedAt': T}],
        })
        self.assertEqual([r['type'] for r in res['rejected']], ['users', 'links'])
        self.assertEqual(User.objects.count(), 2)
        self.assertEqual(Link.objects.count(), 0)

    def test_cant_edit_a_claimed_users_profile(self):
        res = self.sync(self.coach, {'users': [{'id': self.other.pk, 'firstName': 'X', 'type': 'player', 'updatedAt': T}]})
        self.assertEqual(res['rejected'][0]['reason'], 'Not allowed.')

    def test_coach_edits_their_youth(self):
        kid = self.add_player(self.coach)
        res = self.sync(self.coach, {'users': [{'id': kid, 'firstName': 'Kiddo', 'lastName': 'One', 'type': 'youth', 'updatedAt': T}]})
        self.assertEqual(res['rejected'], [])
        self.assertEqual(User.objects.get(pk=kid).first_name, 'Kiddo')

    def test_newer_edit_wins(self):
        sent = self.sync(self.coach, {'stats': [shot('a1', self.coach.pk, updated_at=T + 10, outcome='missed')]})
        shot_id = sent['changes']['stats'][0]['id']
        res = self.sync(self.coach, {'stats': [shot('a1', self.coach.pk, updated_at=T + 5, outcome='made')]})
        self.assertEqual(Stat.objects.get(pk=shot_id).outcome, 'missed')
        # The phone with the older edit gets the newer one back.
        self.assertEqual(res['changes']['stats'][0]['outcome'], 'missed')

    def test_delete_reaches_other_phones(self):
        kid = self.add_player(self.coach)
        res = self.sync(self.coach, {'stats': [shot('a1', kid)]})
        cursor, shot_id = res['cursor'], res['changes']['stats'][0]['id']
        self.sync(self.coach, {'stats': [{'id': shot_id, 'updatedAt': T + 1, 'deleted': True}]})
        res = self.sync(self.coach, cursor=cursor)
        self.assertTrue(res['changes']['stats'][0]['deleted'])
        # A fresh phone doesn't get deleted records at all.
        self.assertEqual(self.sync(self.coach)['changes']['stats'], [])

    def test_deleting_a_record_that_never_synced_does_nothing(self):
        res = self.sync(self.coach, {'stats': [{'clientId': 'a1', 'updatedAt': T, 'deleted': True}]})
        self.assertEqual(res['rejected'], [])
        self.assertEqual(Stat.objects.count(), 0)

    def test_removing_a_link_stops_access(self):
        kid = self.add_player(self.coach)
        link_id = Link.objects.get(member_id=kid).pk
        res = self.sync(self.coach, {'links': [{'id': link_id, 'updatedAt': T + 1, 'deleted': True}]})
        self.assertEqual(res['rejected'], [])
        res = self.sync(self.coach, {'stats': [shot('a1', kid)]})
        self.assertEqual(res['rejected'][0]['clientId'], 'a1')

    def test_a_parent_removing_a_youth_tells_the_other_parents(self):
        mom = User.objects.create_user('mom@example.com', 'pw-12345678', is_parent=True, first_name='Mo')
        dad = User.objects.create_user('dad@example.com', 'pw-12345678', is_parent=True)
        kid = self.add_player(mom)
        for manager, role in [(dad, Link.Role.PARENT), (self.coach, Link.Role.COACH)]:
            Link.objects.create(manager=manager, member_id=kid, role=role, updated_at=timezone.now(), version=next_version())
        link_id = Link.objects.get(manager=mom).pk
        self.sync(mom, {'links': [{'id': link_id, 'updatedAt': T + 1, 'deleted': True}]})
        # Sending the removal again doesn't tell them twice.
        self.sync(mom, {'links': [{'id': link_id, 'updatedAt': T + 2, 'deleted': True}]})
        self.assertEqual(list(Notification.objects.values_list('user', 'kind', 'youth', 'removed_by')),
                         [(dad.pk, 'parent_removed', kid, mom.pk)])
        note = self.client_for(dad).get('/api/notifications/').data['notifications'][0]
        self.assertEqual(note['parentRemoved']['removedBy']['firstName'], 'Mo')

    def test_a_coach_removing_a_youth_tells_nobody(self):
        kid = self.add_player(self.coach)
        parent = User.objects.create_user('p@example.com', 'pw-12345678', is_parent=True)
        Link.objects.create(manager=parent, member_id=kid, role=Link.Role.PARENT, updated_at=timezone.now(), version=next_version())
        link_id = Link.objects.get(manager=self.coach).pk
        self.sync(self.coach, {'links': [{'id': link_id, 'updatedAt': T + 1, 'deleted': True}]})
        self.assertFalse(Notification.objects.exists())

    def test_a_player_of_18_can_remove_a_parent(self):
        mom = User.objects.create_user('mom@example.com', 'pw-12345678', is_parent=True)
        dad = User.objects.create_user('dad@example.com', 'pw-12345678', is_parent=True)
        player = User.objects.create_user('p@example.com', 'pw-12345678', is_player=True, birth_date=date.fromisoformat(years_ago(18)))
        for parent in [mom, dad]:
            Link.objects.create(manager=parent, member=player, role=Link.Role.PARENT, updated_at=timezone.now(), version=next_version())
        link_id = Link.objects.get(manager=mom).pk
        res = self.sync(player, {'links': [{'id': link_id, 'updatedAt': T + 1, 'deleted': True}]})
        self.assertEqual(res['rejected'], [])
        self.assertTrue(Link.objects.get(pk=link_id).deleted)
        # The parent they removed is told, but their other parent isn't told a parent removed a youth.
        self.assertEqual(list(Notification.objects.values_list('user', 'kind', 'player')), [(mom.pk, 'removed_by_player', player.pk)])
        self.sync(player, {'links': [{'id': link_id, 'updatedAt': T + 2, 'deleted': True}]})
        self.assertEqual(Notification.objects.count(), 1)
        # They can't change how a parent is related to them.
        dad_link = Link.objects.get(manager=dad).pk
        res = self.sync(player, {'links': [{'id': dad_link, 'relationship': 'grandmother', 'updatedAt': T + 1}]})
        self.assertEqual(len(res['rejected']), 1)

    def test_a_player_under_18_cant_remove_a_parent_or_a_coach(self):
        mom = User.objects.create_user('mom@example.com', 'pw-12345678', is_parent=True)
        player = User.objects.create_user('p@example.com', 'pw-12345678', is_player=True, birth_date=date.fromisoformat(years_ago(18, days=-1)))
        link = Link.objects.create(manager=mom, member=player, role=Link.Role.PARENT, updated_at=timezone.now(), version=next_version())
        coach_link = Link.objects.create(
            manager=self.coach, member=player, role=Link.Role.COACH, updated_at=timezone.now(), version=next_version()
        )
        res = self.sync(player, {'links': [{'id': link.pk, 'updatedAt': T + 1, 'deleted': True}]})
        self.assertEqual(len(res['rejected']), 1)
        User.objects.filter(pk=player.pk).update(birth_date=years_ago(18))
        player.refresh_from_db()
        res = self.sync(player, {'links': [{'id': coach_link.pk, 'updatedAt': T + 1, 'deleted': True}]})
        self.assertEqual(len(res['rejected']), 1)
        self.assertFalse(Link.objects.filter(deleted=True).exists())
        self.assertFalse(Notification.objects.exists())

    def test_links_can_only_be_deleted_by_syncing(self):
        kid = self.add_player(self.coach)
        link = Link.objects.get(member_id=kid)
        res = self.sync(self.coach, {'links': [{'id': link.pk, 'role': 'parent', 'updatedAt': T + 1}]})
        self.assertEqual(len(res['rejected']), 1)
        link.refresh_from_db()
        self.assertEqual(link.role, 'coach')

    def test_family_can_change_their_relationship(self):
        kid = self.add_player(self.coach)
        link = Link.objects.get(member_id=kid)
        link.role, link.relationship = Link.Role.PARENT, Link.Relationship.MOTHER
        link.save()
        res = self.sync(self.coach, {'links': [{'id': link.pk, 'relationship': 'grandmother', 'updatedAt': T + 1}]})
        self.assertEqual(res['rejected'], [])
        self.assertEqual(res['changes']['links'][0]['relationship'], 'grandmother')
        res = self.sync(self.coach, {'links': [{'id': link.pk, 'relationship': 'cousin', 'updatedAt': T + 2}]})
        self.assertEqual(len(res['rejected']), 1)
        link.refresh_from_db()
        self.assertEqual(link.relationship, 'grandmother')

    def test_coaches_have_no_relationship_to_change(self):
        kid = self.add_player(self.coach)
        link = Link.objects.get(member_id=kid)
        res = self.sync(self.coach, {'links': [{'id': link.pk, 'relationship': 'father', 'updatedAt': T + 1}]})
        self.assertEqual(len(res['rejected']), 1)
        link.refresh_from_db()
        self.assertEqual(link.relationship, '')

    def test_newly_linked_manager_gets_the_players_whole_history(self):
        kid = self.add_player(self.coach)
        self.sync(self.coach, {'stats': [shot('a1', kid)]})
        parent = User.objects.create_user('parent@example.com', 'pw-12345678', is_parent=True)
        cursor = self.sync(parent)['cursor']
        # The parent accepts an invite after the shot was recorded.
        youth = User.objects.get(pk=kid)
        token, *_ = create_invite(youth, self.coach, email='parent@example.com')
        accept(find_invite(token), parent)
        res = self.sync(parent, cursor=cursor)
        self.assertEqual([s['clientId'] for s in res['changes']['stats']], ['a1'])

    def test_claimed_player_sees_shots_their_coach_recorded(self):
        kid_id = self.add_player(self.coach)
        self.sync(self.coach, {'stats': [shot('a1', kid_id)]})
        kid = User.objects.get(pk=kid_id)
        kid.set_password('pw-12345678')
        kid.save()
        res = self.sync(kid)
        self.assertEqual([s['clientId'] for s in res['changes']['stats']], ['a1'])
        self.assertEqual([m['id'] for m in res['changes']['followers']], [self.coach.pk])
        self.assertEqual(res['changes']['managers'], res['changes']['followers'])

    def test_two_kids_on_one_phone_sync_with_their_own_logins(self):
        parent = User.objects.create_user('parent@example.com', 'pw-12345678', is_parent=True)
        kids = [User.objects.get(pk=self.add_player(parent)) for _ in range(2)]
        for kid in kids:
            # The same phone may reuse clientIds across the accounts logged in on it.
            res = self.sync(kid, {'stats': [shot('a1', kid.pk), shot('a2', kid.pk)]})
            self.assertEqual(res['rejected'], [])
        self.assertEqual(Stat.objects.filter(player=kids[0]).count(), 2)
        self.assertEqual(Stat.objects.filter(player=kids[1]).count(), 2)
        self.assertEqual(len(self.sync(parent)['changes']['stats']), 4)

    def test_bad_records_are_rejected_without_blocking_good_ones(self):
        res = self.sync(self.coach, {'stats': [
            shot('bad-x', self.coach.pk, x=80),
            shot('bad-result', self.coach.pk, outcome='dunk'),
            shot('bad-time', self.coach.pk, updatedAt='yesterday'),
            shot('bad-player', 'someone'),
            'not an object',
            shot('good', self.coach.pk),
        ]})
        self.assertEqual(len(res['rejected']), 5)
        self.assertEqual([s['clientId'] for s in res['changes']['stats']], ['good'])

    def test_practice_locations_and_sessions(self):
        res = self.sync(self.coach, {
            'practiceLocations': [
                {'clientId': 'gym', 'name': 'Gym', 'customShots': [{'id': 'c1', 'name': 'Floater'}], 'updatedAt': T},
            ],
            # Made offline with the location, so they name it by its clientId.
            'practiceSessions': [
                {'clientId': 'p1', 'locationClientId': 'gym', 'shot': 'c1', 'made': 7, 'attempts': 10, 'date': T, 'updatedAt': T},
                {'clientId': 'p2', 'locationClientId': 'gym', 'shot': 'corner-left', 'made': 11, 'attempts': 10, 'date': T, 'updatedAt': T},
            ],
        })
        self.assertEqual([r['clientId'] for r in res['rejected']], ['p2'])
        location = res['changes']['practiceLocations'][0]
        self.assertEqual(location['customShots'], [{'id': 'c1', 'name': 'Floater'}])
        self.assertEqual(res['changes']['practiceSessions'][0]['locationId'], location['id'])

        # Later sessions can use the location's id.
        res = self.sync(self.coach, {'practiceSessions': [
            {'clientId': 'p3', 'locationId': location['id'], 'shot': 'c1', 'made': 1, 'attempts': 2, 'date': T, 'updatedAt': T},
        ]})
        self.assertEqual(res['rejected'], [])
        self.assertEqual(PracticeSession.objects.count(), 2)

        # Practice data is private to its owner.
        other = self.sync(self.other, {'practiceSessions': [
            {'clientId': 'p4', 'locationId': location['id'], 'shot': 'c1', 'made': 1, 'attempts': 1, 'date': T, 'updatedAt': T},
        ]})
        self.assertEqual(other['changes']['practiceLocations'], [])
        self.assertEqual([r['clientId'] for r in other['rejected']], ['p4'])

    def test_coach_records_practice_for_their_player(self):
        kid = self.add_player(self.coach)
        res = self.sync(self.coach, {
            'practiceLocations': [{'clientId': 'park', 'playerId': kid, 'name': 'Park', 'updatedAt': T}],
            'practiceSessions': [
                {'clientId': 's1', 'locationClientId': 'park', 'shot': 'wing-left', 'made': 3, 'attempts': 5, 'date': T, 'updatedAt': T},
            ],
        })
        self.assertEqual(res['rejected'], [])
        self.assertEqual(res['changes']['practiceSessions'][0]['playerId'], kid)
        self.assertEqual(PracticeSession.objects.get().player_id, kid)
        # The player sees it too.
        mine = self.sync(User.objects.get(pk=kid))
        self.assertEqual([l['name'] for l in mine['changes']['practiceLocations']], ['Park'])
        self.assertEqual(len(mine['changes']['practiceSessions']), 1)
        # Someone who doesn't manage the player can't record for them.
        res = self.sync(self.other, {'practiceLocations': [{'clientId': 'x', 'playerId': kid, 'name': 'X', 'updatedAt': T}]})
        self.assertEqual(len(res['rejected']), 1)

    def test_each_kind_of_stat_is_checked_against_its_sport(self):
        me = self.coach.pk
        res = self.sync(self.coach, {'stats': [
            shot('ft', me, kind='free_throw', outcome='missed', x=None, y=None),
            shot('reb', me, kind='rebound', outcome=None, x=None, y=None),
            shot('no-place', me, x=None),
            shot('bad-kind', me, kind='touchdown'),
            shot('bad-outcome', me, kind='free_throw', outcome='madeFoul'),
            shot('bad-detail', me, detail='big'),
        ]})
        self.assertEqual([r['clientId'] for r in res['rejected']], ['no-place', 'bad-kind', 'bad-outcome', 'bad-detail'])
        stats = {s['clientId']: s for s in res['changes']['stats']}
        self.assertEqual((stats['ft']['x'], stats['ft']['outcome']), (None, 'missed'))
        self.assertEqual(stats['reb']['outcome'], None)

    def test_a_stat_without_a_sport_is_basketball(self):
        record = shot('a1', self.coach.pk)
        del record['sport']
        res = self.sync(self.coach, {'stats': [record]})
        self.assertEqual(res['changes']['stats'][0]['sport'], 'basketball')

    def test_drill_sessions(self):
        kid = self.add_player(self.coach)
        drill = {'drill': 'pound', 'sets': 3, 'date': T, 'updatedAt': T}
        res = self.sync(self.coach, {'drillSessions': [
            {'clientId': 'd1', 'playerId': kid} | drill,
            {'clientId': 'mine'} | drill,
            {'clientId': 'none', 'playerId': kid} | drill | {'sets': 0},
            {'clientId': 'typo', 'playerId': kid} | drill | {'sets': 5000},
            {'clientId': 'no-drill', 'playerId': kid} | drill | {'drill': ''},
        ]})
        self.assertEqual([r['clientId'] for r in res['rejected']], ['none', 'typo', 'no-drill'])
        saved = {d['clientId']: d for d in res['changes']['drillSessions']}
        self.assertEqual((saved['d1']['playerId'], saved['d1']['sets'], saved['d1']['sport']), (kid, 3, 'basketball'))
        self.assertEqual(saved['mine']['playerId'], self.coach.pk)

        # The player sees what their coach recorded; someone else can't see it or record for them.
        self.assertEqual(len(self.sync(User.objects.get(pk=kid))['changes']['drillSessions']), 1)
        res = self.sync(self.other, {'drillSessions': [{'clientId': 'x', 'playerId': kid} | drill]})
        self.assertEqual((len(res['rejected']), res['changes']['drillSessions']), (1, []))

        res = self.sync(self.coach, {'drillSessions': [{'id': saved['d1']['id'], 'updatedAt': T + 1, 'deleted': True}]})
        self.assertEqual(res['rejected'], [])
        self.assertEqual([d['clientId'] for d in self.sync(self.coach)['changes']['drillSessions']], ['mine'])

    def test_soccer_has_no_stats_yet(self):
        self.coach.beta_features = ['multisport']
        self.coach.save()
        res = self.sync(self.coach, {'stats': [shot('g1', self.coach.pk, sport='soccer', x=40, y=110, outcome='goal')]})
        self.assertEqual(res['rejected'][0]['reason'], "Soccer doesn't have stats yet.")
        self.assertEqual(Stat.objects.count(), 0)

    def test_only_the_multisport_beta_sees_other_sports(self):
        kid = self.add_player(self.coach)
        field = {'clientId': 'field', 'playerId': kid, 'sport': 'soccer', 'name': 'Field', 'updatedAt': T}
        res = self.sync(self.coach, {'practiceLocations': [field]})
        self.assertEqual(res['rejected'][0]['reason'], 'sport must be one of basketball.')

        self.coach.beta_features = ['multisport']
        self.coach.save()
        res = self.sync(self.coach, {
            'practiceLocations': [field, {'clientId': 'gym', 'playerId': kid, 'name': 'Gym', 'updatedAt': T}],
            'practiceSessions': [
                {'clientId': 's1', 'locationClientId': 'field', 'shot': 'corner', 'made': 2, 'attempts': 5, 'date': T, 'updatedAt': T},
            ],
        })
        self.assertEqual(res['rejected'], [])
        self.assertEqual({l['sport'] for l in res['changes']['practiceLocations']}, {'soccer', 'basketball'})
        self.assertEqual(res['changes']['practiceSessions'][0]['sport'], 'soccer')
        field_id = next(l['id'] for l in res['changes']['practiceLocations'] if l['sport'] == 'soccer')

        # The kid's parent doesn't have the beta: they only get basketball, and can't touch the soccer field.
        parent = User.objects.create_user('parent@example.com', 'pw-12345678', is_parent=True)
        Link.objects.create(manager=parent, member_id=kid, role=Link.Role.PARENT, updated_at=timezone.now(), version=next_version())
        res = self.sync(parent)
        self.assertEqual([l['name'] for l in res['changes']['practiceLocations']], ['Gym'])
        self.assertEqual(res['changes']['practiceSessions'], [])
        res = self.sync(parent, {'practiceLocations': [{'id': field_id, 'updatedAt': T + 1, 'deleted': True}]})
        self.assertEqual(res['rejected'][0]['reason'], 'No record has that id.')
        self.assertFalse(PracticeLocation.objects.get(pk=field_id).deleted)

    def test_needs_login(self):
        self.assertEqual(APIClient().post('/api/sync/', {}, format='json').status_code, 401)
