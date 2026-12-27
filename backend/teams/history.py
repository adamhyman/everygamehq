"""The teams people have been on, for their pages: a coach's coaching history (public teams only, for anyone), and
for someone logged in, the teams they shared with the person whose page it is: coaching together, playing together,
coaching or being coached by them, and teams this coach coached their children on."""
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from django.db.models import Q

from accounts.models import Link

from .models import PastStaff, Team, TeamMember, TeamStaff

COACHING = (TeamStaff.Role.HEAD_COACH, TeamStaff.Role.ASSISTANT)
RELATED = ('team__league', 'team__division__season', 'team__organization')


@dataclass
class Stint:
    """A time someone was on a team: as one of its staff (by role), or as a player ('player'). end is None while
    they still are."""

    team: Team
    user_id: int
    role: str
    start: datetime
    end: datetime | None

    def overlaps(self, other):
        return (other.end is None or self.start < other.end) and (self.end is None or other.start < self.end)


def staff_stints(users):
    """Times they helped run teams, now and before. A league's team only counts once it's announced, since until
    then only its admins see it."""
    seen = Q(team__league__isnull=True) | Q(team__announced_at__isnull=False)
    now = [
        Stint(s.team, s.user_id, s.role, s.created_at, None)
        for s in TeamStaff.objects.filter(seen, user__in=users).select_related(*RELATED)
    ]
    before = [
        Stint(s.team, s.user_id, s.role, s.started_at, s.ended_at)
        for s in PastStaff.objects.filter(user__in=users).select_related(*RELATED)
    ]
    return now + before


def player_stints(users):
    return [
        Stint(m.team, m.player_id, 'player', m.joined_at, m.left_at)
        for m in TeamMember.objects.filter(player__in=users).select_related(*RELATED)
    ]


def local_date(team, moment):
    return moment.astimezone(ZoneInfo(team.timezone)).date().isoformat() if moment else None


def team_entry(team, stints, viewer):
    """A team as a history row shows it, with when, from the first of these stints to the last (or still on it)."""
    from .views import sees

    division = team.division
    return {
        'id': team.id,
        'name': team.name,
        'sport': team.sport,
        'league': {'slug': team.league.slug, 'name': team.league.name} if team.league else None,
        'season': division.season.name if division else None,
        'division': division.name if division else None,
        'from': local_date(team, min(s.start for s in stints)),
        'to': None if any(s.end is None for s in stints) else local_date(team, max(s.end for s in stints)),
        # Whether the viewer can open its page: a public team, or one they can still see.
        'canOpen': team.is_public() or (viewer is not None and sees(viewer, team)),
    }


def newest_first(entries):
    # Current teams first, then by when they ended, then started.
    return sorted(entries, key=lambda e: (e['to'] is None, e['to'] or '', e['from']), reverse=True)


def roles(stints):
    return list(dict.fromkeys(s.role for s in stints))


def coaching_history(coach, viewer):
    """Teams they've coached that have public pages, for anyone who views their page."""
    by_team = {}
    for s in staff_stints([coach]):
        if s.role in COACHING and s.team.is_public():
            by_team.setdefault(s.team.id, []).append(s)
    return newest_first(team_entry(stints[0].team, stints, viewer) | {'roles': roles(stints)} for stints in by_team.values())


def shared_history(person, page_role, viewer):
    """Teams the viewer shared with person while both were on them: on a coach's page, ones the viewer coached with
    them, played for them, or their children played for them; on a player's page, ones the viewer coached them on or
    played on with them. Each lists person's roles and the viewer's (or their children's, by name)."""
    if page_role == 'coach':
        theirs = staff_stints([person])
        children = {
            link.member_id: link.member
            for link in Link.objects.filter(manager=viewer, role=Link.Role.PARENT, deleted=False).select_related('member')
        }
        children.pop(person.id, None)
        mine = staff_stints([viewer]) + player_stints([viewer, *children])
    else:
        theirs = player_stints([person])
        mine = staff_stints([viewer]) + player_stints([viewer])
    by_team = {}
    for their in theirs:
        for my in mine:
            if their.team.id == my.team.id and their.overlaps(my):
                found = by_team.setdefault(their.team.id, {'theirs': [], 'mine': []})
                found['theirs'].append(their)
                found['mine'].append(my)
    entries = []
    for found in by_team.values():
        # The time both were on it.
        both = [
            Stint(t.team, 0, '', max(t.start, m.start), min((x for x in (t.end, m.end) if x), default=None))
            for t, m in zip(found['theirs'], found['mine'])
        ]
        you = {}
        for my in found['mine']:
            name = None if my.user_id == viewer.id else children[my.user_id].first_name or 'Your child'
            you.setdefault((name, my.role), {'name': name, 'role': my.role})
        entries.append(
            team_entry(found['theirs'][0].team, both, viewer) | {'roles': roles(found['theirs']), 'you': list(you.values())}
        )
    return newest_first(entries)
