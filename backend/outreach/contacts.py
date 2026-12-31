"""The Contact Center on someone's Account page: every coach and organization that can send them messages and event
invites, because of which of their players, and who sees their email and phone number on a roster or a league
sign-up. Like who coaches whom (accounts/coaching.py), it's worked out each time rather than saved.

Messages about a youth go to their parents and guardians, and an adult player gets their own, so someone's players
here are themselves and the youth they're parent or guardian of."""

from accounts.coaching import coached_players, org_coached_players
from accounts.models import Link, User, public_json
from leagues.models import Registration
from organizations.models import Organization
from scheduling.models import CoachEvent
from teams.history import COACHING
from teams.models import PastStaff, Team, TeamMember, TeamStaff

from .models import BlockedSender


def players_of(user):
    """Ids of the players whose messages this person gets: themselves, and the youth they're parent or guardian of."""
    youth = Link.objects.filter(
        manager=user, deleted=False, member__type=User.Type.YOUTH, member__is_active=True
    ).values_list('member_id', flat=True)
    return {user.pk, *youth}


def senders(user, players):
    """{('coach', id) or ('organization', id): (the coach or organization, the ids of these players they coached in
    the last year)}. Only people and organizations who were ever on a team or at an event with one of these players
    are checked, then each by the same rules messages are sent by."""
    teams = TeamMember.objects.filter(player__in=players).values('team')
    events = CoachEvent.objects.filter(signups__person__in=players).distinct()
    coach_ids = set(TeamStaff.objects.filter(team__in=teams, role__in=COACHING).values_list('user_id', flat=True))
    coach_ids |= set(PastStaff.objects.filter(team__in=teams, role__in=COACHING).values_list('user_id', flat=True))
    coach_ids |= set(events.values_list('coach_id', flat=True))
    coach_ids |= set(CoachEvent.other_coaches.through.objects.filter(coachevent__in=events).values_list('user_id', flat=True))
    coach_ids.discard(user.pk)
    org_ids = set()
    for org, league_org in Team.objects.filter(pk__in=teams).values_list('organization_id', 'league__organization_id'):
        org_ids |= {org, league_org}
    org_ids |= set(events.values_list('organization_id', flat=True))
    org_ids.discard(None)

    found = {}
    for coach in User.objects.filter(pk__in=coach_ids, is_coach=True, is_active=True):
        if mine := coached_players(coach) & players:
            found['coach', coach.pk] = (coach, mine)
    for org in Organization.objects.filter(pk__in=org_ids):
        if mine := org_coached_players(org) & players:
            found['organization', org.pk] = (org, mine)
    return found


def roster_contacts(user, players):
    """(staff, leagues): who sees this person's email and phone number now. staff is {user id: (them, [the teams
    whose roster shows it to them])}, the teams one of these players is on now. leagues is {league id: (league, ids
    of the players)} whose admins see it, on a team's roster or the sign-ups this person made."""
    on = TeamMember.objects.filter(player__in=players, left_at__isnull=True).select_related('team__league')
    teams = {}
    for member in on:
        teams.setdefault(member.team_id, (member.team, set()))[1].add(member.player_id)
    staff = {}
    for s in TeamStaff.objects.filter(team__in=teams, user__is_active=True).exclude(user=user).select_related('user', 'team'):
        staff.setdefault(s.user_id, (s.user, []))[1].append(s.team)
    leagues = {}
    for team, ids in teams.values():
        if team.league_id:
            leagues.setdefault(team.league_id, (team.league, set()))[1].update(ids)
    for registration in Registration.objects.filter(registered_by=user).select_related('season__league'):
        league = registration.season.league
        leagues.setdefault(league.pk, (league, set()))[1].add(registration.player_id)
    # Leagues this person runs already see everything.
    for league_id in [pk for pk, (league, _) in leagues.items() if league.runners().filter(pk=user.pk).exists()]:
        del leagues[league_id]
    return staff, leagues


def org_json(org):
    return {'id': org.id, 'slug': org.slug, 'name': org.name}


def contact_center(user):
    """What the Contact Center shows, as JSON."""
    if user.type == User.Type.YOUTH:
        # A youth's messages go to their parents and guardians.
        return {'players': [], 'senders': [], 'leagues': []}
    players = players_of(user)
    found = senders(user, players)
    staff, leagues = roster_contacts(user, players)
    stopped = {
        ('organization', b.organization_id) if b.organization_id else ('coach', b.coach_id): b
        for b in BlockedSender.objects.stopped().filter(user=user).select_related('coach', 'organization')
    }

    rows = {}
    for key, (who, ids) in found.items():
        rows[key] = {'who': who, 'players': ids, 'teams': []}
    for pk, (person, teams) in staff.items():
        rows.setdefault(('coach', pk), {'who': person, 'players': set(), 'teams': []})['teams'] = teams
    # Ones they stopped stay listed, to start again, after they've stopped coaching anyone here.
    for key, b in stopped.items():
        rows.setdefault(key, {'who': b.organization or b.coach, 'players': set(), 'teams': []})

    listed = []
    for (kind, _), row in rows.items():
        who, block = row['who'], stopped.get((kind, row['who'].pk))
        org = kind == 'organization'
        listed.append({
            'name': who.name if org else who.full_name or 'A coach',
            'coach': None if org else public_json(who),
            'organization': org_json(who) if org else None,
            # The players they coached in the last year, which lets them send messages and event invites.
            'players': sorted(row['players']),
            # The teams whose roster shows them this person's email and phone number.
            'teams': [{'id': t.id, 'name': t.name} for t in sorted(row['teams'], key=lambda t: t.name)],
            # Which of theirs they stopped: sent as messages in EveryGameHQ, by email, or both. None for neither.
            'stopped': {'id': block.id, 'messages': block.messages, 'emails': block.emails} if block else None,
        })
    listed.sort(key=lambda r: r['name'].lower())

    shown = set(players) | {p for r in listed for p in r['players']} | {p for _, ids in leagues.values() for p in ids}
    people = User.objects.filter(pk__in=shown).order_by('first_name')
    return {
        'players': [{'id': p.id, 'firstName': p.first_name or 'No name', 'you': p.pk == user.pk} for p in people],
        'senders': listed,
        'leagues': sorted(
            ({'slug': league.slug, 'name': league.name, 'players': sorted(ids)} for league, ids in leagues.values()),
            key=lambda r: r['name'].lower(),
        ),
    }
