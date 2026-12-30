"""Who's in a conversation, and what they can do there.

A team's chat is for the people who run the team (its coaches and manager), the parents and guardians of its youth
players, its adult players, the admins of the organization it plays for, or whose league it's in, and that league's own admins. It's worked out
from the team each time, so people come and go with the roster. A conversation between an organization and someone is
for that person and all of the organization's admins, also worked out each time. Only adults are ever in
conversations."""

from collections import defaultdict

from django.db.models import Q

from accounts.coaching import coached_players
from accounts.models import Link, User
from organizations.models import OrganizationStaff
from teams.models import Team, TeamMember, TeamStaff

from .models import Conversation, Member


def can_message(user):
    """Only active adults use messages: a youth's parents and guardians get them for them."""
    return user.is_authenticated and user.is_active and user.type == User.Type.ADULT


def adults(queryset):
    return queryset.filter(is_active=True, type=User.Type.ADULT)


def team_organization_id(team):
    """The organization a team plays for, or whose league it's in."""
    if team.organization_id:
        return team.organization_id
    return team.league.organization_id if team.league_id else None


def team_admins(team):
    """Who can read and post in a team's chat as an admin: its organization's admins, and for a league's team, the
    league's own admins."""
    found = Q(pk__in=[])
    if org := team_organization_id(team):
        found |= Q(organization_staff__organization=org, organization_staff__role=OrganizationStaff.Role.ADMIN)
    if team.league_id:
        found |= Q(leagues_run=team.league_id)
    return adults(User.objects.filter(found)).distinct()


def league_admin_ids(team):
    """The league's own admins, to tell them apart from its organization's."""
    return set(team.league.admins.values_list('pk', flat=True)) if team.league_id else set()


def team_people(team):
    """{user: role} for everyone in a team's chat: 'coach', 'manager', 'admin', 'player' (an adult player), or
    'family' (parent or guardian of a youth player). Someone with more than one is shown by the first of these."""
    found = {}
    for staff in team.staff.filter(user__is_active=True, user__type=User.Type.ADULT).select_related('user'):
        found[staff.user] = 'manager' if staff.role == TeamStaff.Role.MANAGER else 'coach'
    for admin in team_admins(team):
        found.setdefault(admin, 'admin')
    players = User.objects.filter(team_memberships__team=team, team_memberships__left_at__isnull=True, is_active=True)
    for player in players.filter(type=User.Type.ADULT):
        found.setdefault(player, 'player')
    youth = players.filter(type=User.Type.YOUTH)
    for parent in adults(User.objects.filter(member_links__member__in=youth, member_links__deleted=False)).distinct():
        found.setdefault(parent, 'family')
    return found


# The order a team chat's members are listed in, by role.
ROLE_ORDER = ['coach', 'manager', 'admin', 'player', 'family']


def team_labels(team):
    """{user id: who they are on the team}, like "Head coach", "Player", or "Kim and Lee's parent or guardian", for
    everyone in its chat. Someone who's more than one is all of them."""
    labels = defaultdict(list)
    for staff in team.staff.filter(user__is_active=True).select_related('user'):
        labels[staff.user_id].append(staff.get_role_display())
    league_admins = league_admin_ids(team)
    for admin in team_admins(team):
        if admin.pk not in labels:
            labels[admin.pk].append('League admin' if admin.pk in league_admins else 'Organization admin')
    players = User.objects.filter(team_memberships__team=team, team_memberships__left_at__isnull=True, is_active=True)
    for player in players.filter(type=User.Type.ADULT):
        labels[player.pk].append('Player')
    children = defaultdict(list)
    links = Link.objects.filter(
        member__in=players.filter(type=User.Type.YOUTH), deleted=False, manager__is_active=True,
    ).select_related('member').order_by('member__first_name')
    for link in links:
        children[link.manager_id].append(link.member.first_name or 'a player')
    for parent, names in children.items():
        whose = names[0] if len(names) == 1 else ', '.join(names[:-1]) + f' and {names[-1]}'
        labels[parent].append(f"{whose}'s parent or guardian")
    return {pk: ' · '.join(found) for pk, found in labels.items()}


def chat_open(team):
    """Whether a team has a chat yet: a league's team once its division's teams are announced."""
    return team.league_id is None or team.announced_at is not None


def runs_chat(user, team):
    """Who posts when only coaches can, and changes that: the team's coaches and manager, and its admins (see
    team_admins)."""
    return team.staff.filter(user=user).exists() or team_admins(team).filter(pk=user.pk).exists()


def in_team_chat(user, team):
    return can_message(user) and chat_open(team) and user in team_people(team)


def my_team_chats(user):
    """The teams whose chats this person is in because of their roster: as a coach or manager, an adult player, or a
    parent or guardian of a youth player. Not as an admin: those show once they've opened one."""
    children = Link.objects.filter(
        manager=user, deleted=False, member__type=User.Type.YOUTH, member__is_active=True,
    ).values('member')
    return Team.objects.filter(
        Q(staff__user=user)
        | Q(members__player=user, members__left_at__isnull=True)
        | Q(members__player__in=children, members__left_at__isnull=True),
        Q(league__isnull=True) | Q(announced_at__isnull=False),
    ).distinct()


def admin_team_chats(user):
    """Team chats this person is in as an organization's or league's admin and has opened."""
    orgs = OrganizationStaff.objects.filter(user=user, role=OrganizationStaff.Role.ADMIN).values('organization')
    return Team.objects.filter(
        Q(organization__in=orgs) | Q(league__organization__in=orgs) | Q(league__admins=user),
        Q(league__isnull=True) | Q(announced_at__isnull=False),
        chat__members__user=user,
    ).distinct()


def organization_admins(organization):
    """Who answers for an organization in its conversations: its admins."""
    return adults(User.objects.filter(
        organization_staff__organization=organization, organization_staff__role=OrganizationStaff.Role.ADMIN,
    )).distinct()


def for_organization(user, conversation):
    """Whether this person is on the organization's side of a conversation between an organization and someone: one
    of its admins, answering for it."""
    return conversation.kind == Conversation.Kind.ORGANIZATION and conversation.person_id != user.pk


def organization_conversation_ids(user):
    """The ids of the conversations between an organization and someone this person is in: as that person, or as one
    of the organization's admins."""
    found = Conversation.objects.filter(kind=Conversation.Kind.ORGANIZATION)
    orgs = OrganizationStaff.objects.filter(user=user, role=OrganizationStaff.Role.ADMIN).values('organization')
    # Asked separately: SQLite can't plan the two together.
    return {*found.filter(person=user).values_list('pk', flat=True), *found.filter(organization__in=orgs).values_list('pk', flat=True)}


def is_member(user, conversation):
    """Whether this person is in the conversation now."""
    if not can_message(user):
        return False
    if conversation.kind == Conversation.Kind.TEAM:
        return in_team_chat(user, conversation.team)
    if conversation.kind == Conversation.Kind.ORGANIZATION:
        return conversation.person_id == user.pk or conversation.organization.is_admin(user)
    return conversation.members.filter(user=user, left_at__isnull=True).exists()


def people_in(conversation):
    """{user: role or None} for everyone in it now, active adults only."""
    if conversation.kind == Conversation.Kind.TEAM:
        return team_people(conversation.team) if chat_open(conversation.team) else {}
    if conversation.kind == Conversation.Kind.ORGANIZATION:
        found = {admin: 'admin' for admin in organization_admins(conversation.organization)}
        person = conversation.person
        if person and person.is_active:
            found[person] = None
        return found
    rows = conversation.members.filter(left_at__isnull=True, user__is_active=True).select_related('user')
    return {m.user: None for m in rows}


BANNED = 'EveryGameHQ stopped you from sending messages. You can still read your conversations.'


def banned(user):
    """Whether EveryGameHQ staff stopped this person sending messages (moderation.MessagingBan)."""
    from moderation.models import MessagingBan

    return MessagingBan.objects.current().filter(user=user).exists()


def can_post(user, conversation):
    """None if this person can post in it now, or why they can't."""
    if banned(user):
        return BANNED
    if conversation.kind == Conversation.Kind.TEAM:
        team = conversation.team
        if team.archived_at:
            return f"{team.name} is archived, so its chat can't get new messages."
        if conversation.coaches_only and not runs_chat(user, team):
            return f"Only {team.name}'s coaches can post in its chat right now."
        return None
    if conversation.kind == Conversation.Kind.ORGANIZATION:
        person = conversation.person
        if person is None or not person.is_active:
            return 'This person is no longer on EveryGameHQ.'
        if user != person and blocks_organization(person, conversation.organization):
            return f"{person.full_name or 'This person'} blocked {conversation.organization.name}, so it can't message them."
        return None
    if conversation.kind == Conversation.Kind.DIRECT:
        other = conversation.members.exclude(user=user).select_related('user').first()
        if other is None or not other.user.is_active:
            return 'This person is no longer on EveryGameHQ.'
        if blocks(other.user, user):
            return f"You can't message {other.user.full_name or 'this person'}."
    return None


def blocks(user, other):
    """Whether user blocked other."""
    return user.message_blocks.filter(blocked=other).exists()


def blocks_organization(user, organization):
    """Whether user blocked the organization from messaging them."""
    return user.message_blocks.filter(organization=organization).exists()


def families_of(user):
    """The youth this person can start a group with all the parents and guardians of: youth on teams whose chats they're
    in, youth they've coached in the last year, and their own children."""
    teams = my_team_chats(user)
    ids = set(TeamMember.objects.filter(team__in=teams, left_at__isnull=True).values_list('player', flat=True))
    ids |= set(Link.objects.filter(manager=user, deleted=False).values_list('member', flat=True))
    if user.is_coach:
        ids |= coached_players(user)
    return User.objects.filter(pk__in=ids, type=User.Type.YOUTH, is_active=True)


def guardians_of(youth):
    return adults(User.objects.filter(member_links__member=youth, member_links__deleted=False)).distinct()


def state_of(user, conversation):
    """Their Member row, made for a team's chat, or a conversation with an organization, the first time they need one."""
    if conversation.kind in (Conversation.Kind.TEAM, Conversation.Kind.ORGANIZATION):
        return Member.objects.get_or_create(conversation=conversation, user=user)[0]
    return conversation.members.filter(user=user).first()
