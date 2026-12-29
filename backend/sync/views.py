"""POST /api/sync/

The phone sends the changes it made since its last sync, plus the cursor from that sync:

    {"cursor": 41, "changes": {"stats": [{"clientId": "a1", "playerId": 7, "updatedAt": ..., ...}], ...}}

Ids are whole numbers the server assigns. A record the phone made, maybe while offline, doesn't have one
yet, so the phone sends it with a clientId instead: text of up to 64 characters that's unique among the
records that user made. Sending a clientId again updates that record instead of adding another, so a sync
that failed partway can simply be sent again. Records that have synced are sent with their id.

Phones can make stats (shots, free throws, rebounds, and so on), practice locations, practice sessions, and drill
sessions. They can't make
users or links: accounts are made online (signing up, or POST /api/auth/youth/), and the server makes
links between parents or guardians and their players. Syncing can edit users, change how a parent or guardian is related to a player, and delete links.

A practice session names its location by locationId, or by locationClientId when the phone made the
location and hasn't learned its id yet. Practice locations and sessions belong to a player (playerId, or the
user if left off), and the player's parents and active coaches (accounts/coaching.py) can record them too. A session's player is its location's.

A drill session is how many sets of one drill (an id from the app's list) a player did, for the player in playerId
or the user if left off.

Stats and practice belong to a sport (tracker/sports.py), which says what stats it has. Only people with the
multi-sport beta see anything but basketball: everyone else can only record basketball, and never gets other sports'
records.

The server saves what the user is allowed to change, then answers with everything the user can see that
changed after the cursor (including the user's own changes, as saved, with their ids and clientIds), and a
new cursor:

    {"cursor": 57, "changes": {...}, "rejected": [{"type": "stats", "id": null, "clientId": "a1", "reason": ...}]}

Times are milliseconds since 1970, as in the app. To delete a record, send {"id", "updatedAt", "deleted": true}.
With cursor 0 the answer is everything, without deleted records.
"""

import json
import math
from datetime import UTC, datetime

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from rest_framework.decorators import api_view
from rest_framework.response import Response

from accounts.coaching import active_coaches, active_players
from accounts.models import Link, Notification, User
from accounts.profiles import ADULT_ACCOUNT_AGE, apply_profile, parse_id
from scheduling.models import CalendarFeed
from tracker.models import DrillSession, PracticeLocation, PracticeSession, Stat
from tracker.sports import BASKETBALL, SPORTS

from .models import current_version, next_version


# More sets of one drill than anyone does in a day, so typos are caught.
MAX_SETS = 1000


class Reject(Exception):
    """The record can't be saved; the reason goes back to the phone."""


def to_time(value, field):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise Reject(f'{field} must be a time in milliseconds.')
    try:
        return datetime.fromtimestamp(value / 1000, tz=UTC)
    except (OverflowError, OSError, ValueError):
        raise Reject(f'{field} is out of range.')


def to_ms(dt):
    return round(dt.timestamp() * 1000)


def text(rec, field, max_length, required=True):
    value = rec.get(field)
    if value is None and not required:
        return ''
    if not isinstance(value, str) or (required and not value.strip()) or len(value) > max_length:
        raise Reject(f'{field} must be text of at most {max_length} characters.')
    return value.strip()


def number(rec, field, low, high):
    value = rec.get(field)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
        raise Reject(f'{field} must be a number from {low} to {high}.')
    return value


def count(rec, field):
    value = rec.get(field)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise Reject(f'{field} must be a whole number of at least 0.')
    return value


def choice(rec, field, choices, required=True):
    value = rec.get(field)
    if value is None and not required:
        return None
    if value not in choices:
        raise Reject(f'{field} must be one of {", ".join(choices)}.')
    return value


def client_id_of(rec, field='clientId'):
    value = rec.get(field)
    if not isinstance(value, str) or not 0 < len(value) <= 64:
        raise Reject(f'{field} must be text of at most 64 characters.')
    return value


class Context:
    def __init__(self, user, request=None):
        self.user = user
        self.request = request
        # The players this user is a parent or guardian of.
        self.children = set(Link.objects.filter(manager=user, deleted=False).values_list('member_id', flat=True))
        # Users whose data this user can see and record: themselves, their children, and the players they coach now
        # (accounts/coaching.py).
        self.players = {user.pk} | self.children | active_players(user)
        # The sports this user sees. Others are left out of what they get, and they can't record them.
        self.sports = set(SPORTS) if user.has_beta(User.BetaFeature.MULTISPORT) else {BASKETBALL}
        # Stamped on every record saved in this sync. Taken before any record is saved, outside the
        # per-record savepoints, so a rejected record can't roll the counter back.
        self.version = None


class Entity:
    """How one kind of record is checked, saved, and sent to phones."""

    model = None
    # The field naming the user who made a record, which scopes its clientId. None if phones can't make them.
    made_by = None
    # Whether records have a sport, so only people who see that sport get them.
    has_sport = False

    def visible(self, ctx):
        """Records this user can see."""
        raise NotImplementedError

    def can_change(self, obj, ctx):
        raise NotImplementedError

    def fields(self, rec, ctx, obj):
        """Model fields from a phone's record. obj is the saved record, or None for a new one."""
        raise NotImplementedError

    def to_json(self, obj):
        raise NotImplementedError

    def after_save(self, obj, ctx):
        pass

    def for_players(self, ids):
        """Everything about these players, for when they become visible to the user."""
        return self.model.objects.none()

    def in_sports(self, records, ctx):
        """Leaves out records in sports this user doesn't see."""
        return records.filter(sport__in=ctx.sports) if self.has_sport else records

    def sport_of(self, rec, ctx, obj):
        """The record's sport: the one sent, or if it's left off, the one it has, or basketball for a new record."""
        if 'sport' not in rec:
            return obj.sport if obj is not None else BASKETBALL
        return choice(rec, 'sport', sorted(ctx.sports))

    def find(self, rec, ctx):
        """The saved record this one is about: by id, or by clientId among the user's records.
        None for a new record."""
        records = self.in_sports(self.model.objects.all(), ctx)
        if rec.get('id') is not None:
            pk = parse_id(rec['id'])
            saved = records.filter(pk=pk).first() if pk else None
            if saved is None:
                raise Reject('No record has that id.')
            return saved
        if self.made_by is None:
            raise Reject('Send the id of a saved record. These can\'t be made by syncing.')
        client_id = client_id_of(rec)
        saved = self.model.objects.filter(**{self.made_by: ctx.user, 'client_id': client_id}).first()
        if saved is not None and not records.filter(pk=saved.pk).exists():
            raise Reject('Conflicts with another record.')
        return saved

    def apply(self, rec, ctx):
        """Saves one record. Returns the record's id if the server already had a newer edit, else None."""
        updated_at = to_time(rec.get('updatedAt'), 'updatedAt')
        deleting = rec.get('deleted') is True
        saved = self.find(rec, ctx)
        if saved is None:
            if deleting:
                return None  # never reached the server, so there is nothing to delete
        elif not self.can_change(saved, ctx):
            raise Reject('Not allowed.')
        elif saved.updated_at >= updated_at:
            return saved.pk
        obj = saved or self.model(client_id=rec['clientId'], **{self.made_by: ctx.user})
        if not deleting:
            for name, value in self.fields(rec, ctx, saved).items():
                setattr(obj, name, value)
        obj.deleted = deleting
        obj.updated_at = updated_at
        obj.version = ctx.version
        obj.save()
        self.after_save(obj, ctx)
        return None

    def changed(self, ctx, cursor, new_cursor):
        records = self.visible(ctx).filter(version__gt=cursor, version__lte=new_cursor)
        return records.filter(deleted=False) if cursor == 0 else records


class Users(Entity):
    model = User

    def visible(self, ctx):
        return User.objects.filter(pk__in=ctx.players)

    def can_change(self, obj, ctx):
        # Your own profile, or your child's while they haven't claimed their account. Coaches can't change profiles.
        return obj.pk == ctx.user.pk or (not obj.claimed and obj.pk in ctx.children)

    def apply(self, rec, ctx):
        if rec.get('id') is None:
            raise Reject('Add youth players with POST /api/auth/youth/, not by syncing.')
        if rec.get('deleted') is True:
            raise Reject('Users can\'t be deleted by syncing. Delete the link instead.')
        updated_at = to_time(rec.get('updatedAt'), 'updatedAt')
        obj = self.find(rec, ctx)
        if not self.can_change(obj, ctx):
            raise Reject('Not allowed.')
        if obj.updated_at >= updated_at:
            return obj.pk
        if rec.get('type', obj.type) != obj.type:
            raise Reject('Change account types with POST /api/auth/account-type/, not by syncing.')
        try:
            apply_profile(obj, rec, ctx.user)
        except ValidationError as e:
            raise Reject(e.messages[0])
        obj.updated_at = updated_at
        try:
            obj.save()
        except IntegrityError:
            raise Reject('That email or phone number belongs to another account.')
        return None

    def changed(self, ctx, cursor, new_cursor):
        return self.visible(ctx).filter(version__gt=cursor, version__lte=new_cursor)

    def for_players(self, ids):
        return User.objects.filter(pk__in=ids)

    def to_json(self, obj):
        return obj.to_json()


class Links(Entity):
    model = Link

    def visible(self, ctx):
        return Link.objects.filter(Q(manager=ctx.user) | Q(member=ctx.user))

    def can_change(self, obj, ctx):
        return obj.manager_id == ctx.user.pk or can_remove_parent(ctx.user, obj)

    def fields(self, rec, ctx, obj):
        # Only family can change how they're related to the player; nothing else about a link changes by syncing.
        if obj.manager_id != ctx.user.pk:
            raise Reject('You can remove a parent or guardian, but not change how they\'re related to you.')
        if set(rec) - {'id', 'updatedAt', 'deleted', 'relationship'} or 'relationship' not in rec:
            raise Reject('Links can only be deleted, or have their relationship changed, by syncing.')
        if rec['relationship'] not in Link.Relationship.values:
            raise Reject('Choose how you\'re related to them from the list.')
        return {'relationship': rec['relationship']}

    def apply(self, rec, ctx):
        pk = parse_id(rec.get('id'))
        was_family = pk is not None and Link.objects.filter(pk=pk, deleted=False).exists()
        newer = super().apply(rec, ctx)
        if was_family and newer is None and rec.get('deleted') is True:
            link = Link.objects.get(pk=pk)
            # They may have had the player's calendar link.
            CalendarFeed.reset(link.member)
            if link.manager_id == ctx.user.pk:
                tell_family_of_removal(link)
            else:
                Notification.objects.create(user=link.manager, kind=Notification.Kind.REMOVED_BY_PLAYER, player=link.member)
        return newer

    def after_save(self, obj, ctx):
        if obj.deleted and obj.manager_id == ctx.user.pk:
            ctx.children.discard(obj.member_id)
            if obj.member_id not in active_players(ctx.user):
                ctx.players.discard(obj.member_id)

    def to_json(self, obj):
        return obj.to_json()


def can_remove_parent(user, link):
    """Whether this link is one of the user's own parents or guardians, and they're old enough to remove them: 18,
    with their own adult account."""
    return (
        link.member_id == user.pk and user.type == User.Type.ADULT and user.age is not None
        and user.age >= ADULT_ACCOUNT_AGE
    )


def tell_family_of_removal(link):
    """Tells a youth's other parents and guardians that this parent or guardian removed the youth."""
    others = Link.objects.filter(
        member=link.member, deleted=False, manager__is_active=True
    ).exclude(manager=link.manager_id)
    Notification.objects.bulk_create(
        Notification(user_id=manager_id, kind=Notification.Kind.PARENT_REMOVED, youth=link.member, removed_by=link.manager)
        for manager_id in others.values_list('manager_id', flat=True)
    )


class Stats(Entity):
    model = Stat
    made_by = 'recorded_by'
    has_sport = True

    def visible(self, ctx):
        return Stat.objects.filter(player_id__in=ctx.players)

    def can_change(self, obj, ctx):
        return obj.player_id in ctx.players

    def fields(self, rec, ctx, obj):
        player_id = rec.get('playerId')
        if parse_id(player_id) is None or player_id not in ctx.players:
            raise Reject('You can\'t record for that player.')
        sport_key = self.sport_of(rec, ctx, obj)
        sport = SPORTS[sport_key]
        if not sport['kinds']:
            raise Reject(f"{sport['name']} doesn't have stats yet.")
        kind = choice(rec, 'kind', list(sport['kinds']))
        spec = sport['kinds'][kind]
        x = y = None
        if spec['position']:
            width, length = sport['field']
            x, y = number(rec, 'x', 0, width), number(rec, 'y', 0, length)
        outcomes = spec['outcomes']
        outcome = choice(rec, 'outcome', outcomes, required=bool(outcomes) and spec.get('outcome_required', True))
        detail = rec.get('detail', {})
        if not isinstance(detail, dict) or len(json.dumps(detail)) > 1000:
            raise Reject('detail must be an object of at most 1000 characters.')
        return {
            'player_id': player_id, 'date': to_time(rec.get('date'), 'date'), 'sport': sport_key,
            'kind': kind, 'x': x, 'y': y, 'outcome': outcome or '', 'detail': detail,
        }

    def for_players(self, ids):
        return Stat.objects.filter(player_id__in=ids, deleted=False)

    def to_json(self, obj):
        return {
            'id': obj.id,
            'clientId': obj.client_id,
            'playerId': obj.player_id,
            'sport': obj.sport,
            'kind': obj.kind,
            'x': obj.x,
            'y': obj.y,
            'outcome': obj.outcome or None,
            'detail': obj.detail,
            'date': to_ms(obj.date),
            'updatedAt': to_ms(obj.updated_at),
            'deleted': obj.deleted,
        }


class PracticeLocations(Entity):
    model = PracticeLocation
    made_by = 'owner'
    has_sport = True

    def visible(self, ctx):
        return PracticeLocation.objects.filter(player_id__in=ctx.players)

    def can_change(self, obj, ctx):
        return obj.player_id in ctx.players

    def for_players(self, ids):
        return PracticeLocation.objects.filter(player_id__in=ids, deleted=False)

    def fields(self, rec, ctx, obj):
        player_id = rec.get('playerId', obj.player_id if obj else ctx.user.pk)
        if parse_id(player_id) is None or player_id not in ctx.players:
            raise Reject('You can\'t record for that player.')
        custom_shots = rec.get('customShots', [])
        if not isinstance(custom_shots, list) or not all(
            isinstance(c, dict) and isinstance(c.get('id'), str) and isinstance(c.get('name'), str)
            for c in custom_shots
        ):
            raise Reject('customShots must be a list of {id, name}.')
        return {
            'player_id': player_id,
            'sport': self.sport_of(rec, ctx, obj),
            'name': text(rec, 'name', 100),
            'custom_shots': [{'id': c['id'][:64], 'name': c['name'][:100]} for c in custom_shots],
        }

    def to_json(self, obj):
        return {
            'id': obj.id,
            'clientId': obj.client_id,
            'playerId': obj.player_id,
            'sport': obj.sport,
            'name': obj.name,
            'customShots': obj.custom_shots,
            'updatedAt': to_ms(obj.updated_at),
            'deleted': obj.deleted,
        }


class PracticeSessions(Entity):
    model = PracticeSession
    made_by = 'owner'
    has_sport = True

    def visible(self, ctx):
        return PracticeSession.objects.filter(player_id__in=ctx.players)

    def can_change(self, obj, ctx):
        return obj.player_id in ctx.players

    def for_players(self, ids):
        return PracticeSession.objects.filter(player_id__in=ids, deleted=False)

    def fields(self, rec, ctx, obj):
        locations = PracticeLocation.objects.filter(player_id__in=ctx.players, sport__in=ctx.sports)
        if rec.get('locationId') is not None:
            location = locations.filter(pk=parse_id(rec['locationId']) or 0).first()
        else:
            location = locations.filter(owner=ctx.user, client_id=client_id_of(rec, 'locationClientId')).first()
        if location is None:
            raise Reject('Unknown location.')
        made, attempts = count(rec, 'made'), count(rec, 'attempts')
        if made > attempts:
            raise Reject('made can\'t be more than attempts.')
        return {
            'location': location,
            'player_id': location.player_id,
            'sport': location.sport,
            'shot': text(rec, 'shot', 64),
            'made': made,
            'attempts': attempts,
            'date': to_time(rec.get('date'), 'date'),
        }

    def to_json(self, obj):
        return {
            'id': obj.id,
            'clientId': obj.client_id,
            'playerId': obj.player_id,
            'locationId': obj.location_id,
            'sport': obj.sport,
            'shot': obj.shot,
            'made': obj.made,
            'attempts': obj.attempts,
            'date': to_ms(obj.date),
            'updatedAt': to_ms(obj.updated_at),
            'deleted': obj.deleted,
        }


class DrillSessions(Entity):
    model = DrillSession
    made_by = 'owner'
    has_sport = True

    def visible(self, ctx):
        return DrillSession.objects.filter(player_id__in=ctx.players)

    def can_change(self, obj, ctx):
        return obj.player_id in ctx.players

    def for_players(self, ids):
        return DrillSession.objects.filter(player_id__in=ids, deleted=False)

    def fields(self, rec, ctx, obj):
        player_id = rec.get('playerId', obj.player_id if obj else ctx.user.pk)
        if parse_id(player_id) is None or player_id not in ctx.players:
            raise Reject('You can\'t record for that player.')
        sets = count(rec, 'sets')
        if not 0 < sets <= MAX_SETS:
            raise Reject(f'sets must be from 1 to {MAX_SETS}.')
        return {
            'player_id': player_id,
            'sport': self.sport_of(rec, ctx, obj),
            'drill': text(rec, 'drill', 64),
            'sets': sets,
            'date': to_time(rec.get('date'), 'date'),
        }

    def to_json(self, obj):
        return {
            'id': obj.id,
            'clientId': obj.client_id,
            'playerId': obj.player_id,
            'sport': obj.sport,
            'drill': obj.drill,
            'sets': obj.sets,
            'date': to_ms(obj.date),
            'updatedAt': to_ms(obj.updated_at),
            'deleted': obj.deleted,
        }


# Saved in this order, so a location exists before the sessions at it.
ENTITIES = {
    'users': Users(),
    'links': Links(),
    'practiceLocations': PracticeLocations(),
    'practiceSessions': PracticeSessions(),
    'stats': Stats(),
    'drillSessions': DrillSessions(),
}


def describe(rec):
    """How a rejected record is identified back to the phone."""
    if not isinstance(rec, dict):
        return {'id': None, 'clientId': None}
    return {'id': rec.get('id'), 'clientId': rec.get('clientId')}


@api_view(['POST'])
def sync(request):
    cursor = request.data.get('cursor', 0)
    changes = request.data.get('changes') or {}
    if isinstance(cursor, bool) or not isinstance(cursor, int) or cursor < 0 or not isinstance(changes, dict):
        return Response({'error': 'Send {"cursor": number, "changes": {...}}.'}, status=400)

    with transaction.atomic():
        ctx = Context(request.user, request)
        if any(changes.get(key) for key in ENTITIES):
            ctx.version = next_version()
        rejected = []
        # Records where the server had a newer edit; they're sent back so the phone catches up.
        stale = {key: set() for key in ENTITIES}
        for key, entity in ENTITIES.items():
            records = changes.get(key) or []
            if not isinstance(records, list):
                return Response({'error': f'changes.{key} must be a list.'}, status=400)
            for rec in records:
                try:
                    if not isinstance(rec, dict):
                        raise Reject('Each record must be an object.')
                    with transaction.atomic():
                        newer = entity.apply(rec, ctx)
                    if newer is not None:
                        stale[key].add(newer)
                except Reject as e:
                    rejected.append({'type': key, **describe(rec), 'reason': str(e)})
                except IntegrityError:
                    rejected.append({'type': key, **describe(rec), 'reason': 'Conflicts with another record.'})

        new_cursor = current_version()
        # Children linked since the cursor: send their whole history, not just recent changes. Coaching isn't saved, so
        # players a coach started coaching since only come with a sync from cursor 0, as the website and app do.
        new_players = set()
        if cursor:
            new_players = set(
                Link.objects.filter(manager=request.user, deleted=False, version__gt=cursor).values_list(
                    'member_id', flat=True
                )
            )
        result = {}
        for key, entity in ENTITIES.items():
            records = entity.changed(ctx, cursor, new_cursor)
            if stale[key]:
                records = records | entity.visible(ctx).filter(pk__in=stale[key])
            if new_players:
                records = records | entity.for_players(new_players)
            records = entity.in_sports(records, ctx)
            result[key] = [entity.to_json(obj) for obj in records.distinct().order_by('pk')]
        # This user's parents and guardians, and the coaches who coach them now: names only. Also sent as managers,
        # for phone apps from before it was renamed.
        followers = User.objects.filter(
            Q(member_links__member=request.user, member_links__deleted=False) | Q(pk__in=active_coaches([request.user.pk])),
            is_active=True,
        )
        result['followers'] = result['managers'] = [u.to_json(full=False) for u in followers.distinct()]

    return Response({'cursor': new_cursor, 'changes': result, 'rejected': rejected})
