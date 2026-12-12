from datetime import date

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts.backends import TEST_EMAIL_DOMAIN, TEST_LOGIN_CODE
from accounts.models import Link, User
from gallery.models import Friendship
from leagues.models import League
from organizations.models import Organization, OrganizationStaff
from sync.models import next_version

# Who they are, and how they're connected: the coach coaches the youth, the parent is the youth's parent, and the
# player and the parent are friends. Grandparent is the youth's grandparent, managing them like a parent. Parent2 is only Youth2's parent, with no coach or friends. CoachMS is a
# coach with the multi-sport beta, and no players yet. ParentMS is YouthMS's and YouthMS2's parent, and all three have the
# multi-sport beta.
# JuniorCoach is a youth of 16 who is a Junior Coach, with Parent as their parent. Each is named after their username, with the last name Test.
# Their email is the key, lowercased, at the test domain.
ACCOUNTS = [
    {'key': 'coach', 'first_name': 'Coach', 'last_name': 'Test', 'username': 'coach', 'is_coach': True},
    {'key': 'parent', 'first_name': 'Parent', 'last_name': 'Test', 'username': 'parent', 'is_parent': True},
    {'key': 'grandparent', 'first_name': 'Grandparent', 'last_name': 'Test', 'username': 'grandparent',
     'is_parent': True},
    {'key': 'kid', 'first_name': 'Youth', 'last_name': 'Test', 'username': 'youth', 'type': User.Type.YOUTH,
     'birth_date': date(2014, 5, 10)},
    {'key': 'player', 'first_name': 'Player', 'last_name': 'Test', 'username': 'player', 'is_player': True},
    {'key': 'parent2', 'first_name': 'Parent2', 'last_name': 'Test', 'username': 'parent2', 'is_parent': True},
    {'key': 'youth2', 'first_name': 'Youth2', 'last_name': 'Test', 'username': 'youth2', 'type': User.Type.YOUTH,
     'birth_date': date(2016, 9, 20)},
    {'key': 'CoachMS', 'first_name': 'CoachMS', 'last_name': 'Test', 'username': 'coachms', 'is_coach': True,
     'beta_features': [User.BetaFeature.MULTISPORT]},
    {'key': 'ParentMS', 'first_name': 'ParentMS', 'last_name': 'Test', 'username': 'parentms', 'is_parent': True,
     'beta_features': [User.BetaFeature.MULTISPORT]},
    {'key': 'YouthMS', 'first_name': 'YouthMS', 'last_name': 'Test', 'username': 'youthms', 'type': User.Type.YOUTH,
     'birth_date': date(2015, 3, 14), 'beta_features': [User.BetaFeature.MULTISPORT]},
    {'key': 'YouthMS2', 'first_name': 'YouthMS2', 'last_name': 'Test', 'username': 'youthms2', 'type': User.Type.YOUTH,
     'birth_date': date(2017, 7, 8), 'beta_features': [User.BetaFeature.MULTISPORT]},
    {'key': 'JuniorCoach', 'first_name': 'JuniorCoach', 'last_name': 'Test', 'username': 'juniorcoach',
     'type': User.Type.YOUTH, 'birth_date': date(2010, 1, 15), 'is_coach': True, 'is_junior_coach': True},
]
LINKS = [
    ('parent', 'kid', Link.Role.PARENT, Link.Relationship.MOTHER),
    ('grandparent', 'kid', Link.Role.PARENT, Link.Relationship.GRANDMOTHER),
    ('coach', 'kid', Link.Role.COACH, ''),
    ('parent2', 'youth2', Link.Role.PARENT, Link.Relationship.FATHER),
    ('ParentMS', 'YouthMS', Link.Role.PARENT, Link.Relationship.MOTHER),
    ('ParentMS', 'YouthMS2', Link.Role.PARENT, Link.Relationship.MOTHER),
    ('parent', 'JuniorCoach', Link.Role.PARENT, Link.Relationship.MOTHER),
]
FRIENDS = [('player', 'parent')]
# Leagues, and who runs each: a basketball league, a soccer one (a beta league) run by the multi-sport coach, and one
# where coaches' own teams apply to play.
LEAGUES = [
    {'slug': 'test-league', 'name': 'Test League', 'sport': 'basketball', 'admin': 'coach'},
    {'slug': 'test-soccer', 'name': 'Test Soccer League', 'sport': 'soccer', 'admin': 'CoachMS'},
    {'slug': 'test-travel', 'name': 'Test Travel League', 'sport': 'basketball', 'admin': 'coach', 'team_mode': 'applications'},
]


def email_of(spec):
    # Lowercase, as login looks emails up.
    return f'{spec["key"].lower()}@{TEST_EMAIL_DOMAIN}'


class Command(BaseCommand):
    help = (
        f'While developing, adds test accounts that log in with the code {TEST_LOGIN_CODE}, and links them: '
        'a coach, a parent and grandparent, their youth player, and an adult player who is friends with the parent. Safe to run '
        'again: it only adds what is missing. Does nothing when DEBUG is off, so they never exist on the real server.'
    )

    def handle(self, *args, **options):
        if not settings.DEBUG:
            self.stderr.write('DEBUG is off, so no test accounts were made.')
            return
        with transaction.atomic():
            users = {spec['key']: self.account(spec) for spec in ACCOUNTS}
            for manager, member, role, relationship in LINKS:
                if not Link.objects.filter(manager=users[manager], member=users[member], deleted=False).exists():
                    Link.objects.create(
                        manager=users[manager], member=users[member], role=role, updated_at=timezone.now(),
                        relationship=relationship, version=next_version(),
                    )
            for a, b in FRIENDS:
                a, b = users[a], users[b]
                pair = Friendship.objects.filter(from_user__in=[a, b], to_user__in=[a, b], status='accepted')
                if not pair.exists():
                    Friendship.objects.create(from_user=a, to_user=b, status='accepted', answered_at=timezone.now())
            for spec in LEAGUES:
                league = League.objects.filter(slug=spec['slug']).first()
                if league is None:
                    league = League.objects.create(
                        organization=Organization.objects.create(name=spec['name']), slug=spec['slug'],
                        name=spec['name'], sport=spec['sport'], team_mode=spec.get('team_mode', 'league_teams'),
                    )
                league.admins.add(users[spec['admin']])
                OrganizationStaff.objects.get_or_create(
                    organization=league.organization, user=users[spec['admin']], defaults={'role': 'admin'},
                )
        for spec in ACCOUNTS:
            self.stdout.write(f'  {spec["first_name"]} {spec["last_name"]}: {email_of(spec)}')
        for spec in LEAGUES:
            self.stdout.write(f'  {spec["name"]}: /league/{spec["slug"]}, run by {spec["admin"]}')
        self.stdout.write(f'Test accounts are ready. Log in with any of these and the code {TEST_LOGIN_CODE}.')

    def account(self, spec):
        fields = {k: v for k, v in spec.items() if k != 'key'}
        email = email_of(spec)
        taken = User.objects.filter(username=fields['username']).exclude(email=email).exists()
        user = User.objects.filter(email=email).first()
        if user is not None:
            # Accounts made by an earlier version of this command get the current names and beta features.
            names = {'first_name': fields['first_name'], 'last_name': fields['last_name']}
            if 'beta_features' in fields:
                names['beta_features'] = fields['beta_features']
            if not taken:
                names['username'] = fields['username']
            if any(getattr(user, k) != v for k, v in names.items()):
                for k, v in names.items():
                    setattr(user, k, v)
                user.updated_at = timezone.now()
                user.save()
            return user
        # Someone may already use the username locally; the account works without one.
        if taken:
            fields.pop('username')
        user = User(email=email, email_verified=True, claimed=fields.get('type') != User.Type.YOUTH, **fields)
        user.set_unusable_password()
        user.save()
        return user
