import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.conf import settings
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import models, transaction
from django.utils import timezone

from sync.models import SyncedModel, next_version
from tracker.sports import BASKETBALL

from .photos import Photo

# For anyone whose time zone isn't known yet.
DEFAULT_TIMEZONE = 'America/Los_Angeles'


def default_silent_hours():
    """9 PM to 7 AM every night, with news about an event that's starting soon let through."""
    return {'start': 21 * 60, 'end': 7 * 60, 'weekend': None, 'urgent': True}


def check_timezone(value):
    """The time zone's name, like America/Denver. Raises ValueError with a message for people."""
    try:
        ZoneInfo(str(value))
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError('Choose a time zone from the list.')
    return str(value)


def normalize_email(value):
    """Lowercased email, or None when blank. Raises ValidationError if it isn't an email."""
    value = (value or '').strip().lower()
    if not value:
        return None
    validate_email(value)
    return value


def normalize_phone(value):
    """Digits with a leading +country code, or None when blank.
    Numbers without a country code are treated as US numbers."""
    value = (value or '').strip()
    digits = re.sub(r'\D', '', value)
    if not digits:
        return None
    if value.startswith('+'):
        phone = '+' + digits
    elif len(digits) == 10:
        phone = '+1' + digits
    elif len(digits) == 11 and digits.startswith('1'):
        phone = '+' + digits
    else:
        raise ValidationError('Enter a phone number with its area code.')
    if not 8 <= len(phone) <= 16:
        raise ValidationError('Enter a valid phone number.')
    return phone


LINK_NAME_PATTERN = re.compile(r'[a-z0-9_-]{3,30}')


def normalize_link_name(value, what='Usernames'):
    """Lowercased, or None when blank: the end of a page's address, like a username in /coach/<username> or an
    event's link name in /event/<slug>. Raises ValidationError if it breaks the rules."""
    value = (value or '').strip().lower()
    if not value:
        return None
    if not LINK_NAME_PATTERN.fullmatch(value):
        raise ValidationError(f'{what} are 3 to 30 letters, numbers, underscores (_), or hyphens (-), with no spaces.')
    return value


def normalize_username(value):
    """The user's page addresses are /player/<username> and /coach/<username>."""
    return normalize_link_name(value)


def link_name_taken(name, exclude=None):
    """Whether a username, event link name, or league or organization link name (current or old) already uses name.
    Link names are unique across all of them, so one name never means two pages. exclude is the user, event, league,
    or organization being changed: its own name, and a league's or organization's own old names, don't count."""
    from django.apps import apps

    if not name:
        return False
    League = apps.get_model('leagues', 'League')
    Organization = apps.get_model('organizations', 'Organization')
    old_league_links = apps.get_model('leagues', 'OldLeagueLink').objects.filter(slug=name)
    if isinstance(exclude, League) and exclude.pk:
        old_league_links = old_league_links.exclude(league=exclude)
    old_organization_links = apps.get_model('organizations', 'OldOrganizationLink').objects.filter(slug=name)
    if isinstance(exclude, Organization) and exclude.pk:
        old_organization_links = old_organization_links.exclude(organization=exclude)
    found = [
        User.objects.filter(username=name),
        apps.get_model('scheduling', 'CoachEvent').objects.filter(slug=name),
        League.objects.filter(slug=name),
        Organization.objects.filter(slug=name),
    ]
    return old_league_links.exists() or old_organization_links.exists() or any(
        (q.exclude(pk=exclude.pk) if isinstance(exclude, q.model) else q).exists() for q in found
    )


class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, email=None, password=None, **fields):
        # People log in with codes, not passwords; only admins use one, for the Django admin.
        # Anyone given a password made their own account, so it counts as claimed.
        fields.setdefault('claimed', password is not None)
        user = self.model(email=normalize_email(email), **fields)
        user.set_password(password)
        user.save()
        return user

    def create_superuser(self, email, password, **fields):
        return self.create_user(email, password, is_staff=True, is_superuser=True, **fields)


class User(AbstractBaseUser, PermissionsMixin):
    class Type(models.TextChoices):
        ADULT = 'adult', 'Adult'
        YOUTH = 'youth', 'Youth'

    # What an adult can be, any or all at once. A youth is a player, added by a coach or parent.
    ROLES = ('player', 'coach', 'parent')

    # Features only some people see while they're being tried out, turned on per account in the admin.
    class BetaFeature(models.TextChoices):
        MULTISPORT = 'multisport', 'Multi-sport'

    first_name = models.CharField(max_length=150, blank=True)
    last_name = models.CharField(max_length=150, blank=True)
    # Either one can be used to log in, so each must be unique when set.
    email = models.EmailField(unique=True, null=True, blank=True)
    phone = models.CharField(max_length=16, unique=True, null=True, blank=True)
    # Optional. Their pages are /player/<username> and /coach/<username>. Always lowercase, see normalize_username.
    username = models.CharField(max_length=30, unique=True, null=True, blank=True)
    type = models.CharField(max_length=10, choices=Type.choices, default=Type.ADULT)
    is_player = models.BooleanField(default=False)
    is_coach = models.BooleanField(default=False)
    is_parent = models.BooleanField(default=False)
    # A youth of 16 or older whose parent let them coach (is_coach is set too). They coach the players parents ask
    # them to, and can be assistant coaches, but can't add youth players, be a head coach, or make their own teams.
    is_junior_coach = models.BooleanField(default=False)
    email_verified = models.BooleanField(default=False)
    phone_verified = models.BooleanField(default=False)
    # Required for youth, and set by their coach or parent. At 18 a youth may switch to an adult account.
    birth_date = models.DateField(null=True, blank=True)
    # Whether a youth signs up for events and answers RSVPs for their teams' events themselves. Their parents always
    # can; only a parent or guardian turns this on.
    can_rsvp = models.BooleanField(default=False)
    created_by = models.ForeignKey('self', null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    # True once the person runs the account themselves: they signed up, or logged in with a code. Until then,
    # the coach or parent who added them manages it. A login link from a parent doesn't count.
    claimed = models.BooleanField(default=False)
    # The sports they play or coach, as keys from tracker/sports.py in that list's order. Only used while they have
    # the multi-sport beta (see active_sports).
    sports = models.JSONField(default=list, blank=True)
    # BetaFeature values this person sees. Everyone else sees the app without them.
    beta_features = models.JSONField(default=list, blank=True)
    is_active = models.BooleanField(default=True)
    # When the account was turned off, and who did it: the person, a youth's parent or guardian, or for a youth turned
    # off along with their parent's account, that parent. Turned off in the admin, these are empty. See
    # accounts/deletion.py.
    deactivated_at = models.DateTimeField(null=True, blank=True)
    deactivated_by = models.ForeignKey('self', null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    # For an account turned off to be deleted: when it's deleted for good, unless it's turned back on first.
    delete_after = models.DateTimeField(null=True, blank=True)
    # For the Django admin, which needs a password.
    is_staff = models.BooleanField(default=False)
    # EveryGameHQ staff, who review reported photos and messages on the Reports page (moderation/). Turned on in the
    # admin. They log in like everyone else.
    is_moderator = models.BooleanField('EveryGameHQ staff', default=False)
    date_joined = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(default=timezone.now)
    version = models.BigIntegerField(default=0, db_index=True)
    # Where they live, like America/Denver, set from their phone or computer. Blank until then. Events keep their
    # own time zones; this is the default for what they set up, like a team. It comes after the fields that use
    # django.utils.timezone, which this name hides from the rest of the class body.
    timezone = models.CharField(max_length=64, blank=True)
    # The colors they picked for their calendar, like {"light": {"event": "#1971c2"}, "dark": {...}}. Anything left out
    # uses the usual color. See accounts/profiles.py:parse_calendar_colors.
    calendar_colors = models.JSONField(default=dict, blank=True)
    # Whether a coach's page (/coach/<username>) shows their email and phone number to people who are logged in.
    # Nobody who isn't logged in sees them.
    coach_page_email = models.BooleanField(default=False)
    coach_page_phone = models.BooleanField(default=False)
    # Which notifications they're also emailed and texted, by category, like {"email": {"answers": "digest"}, "text":
    # {"event_changes": false}}. Anything left out uses the category's default. See accounts/notify.py.
    notification_settings = models.JSONField(default=dict, blank=True)
    # When texts wait until morning, like {"start": 1260, "end": 420, "weekend": null, "urgent": true}, in minutes after
    # midnight where they live, or None for no silent hours. See accounts/notify.py:parse_silent_hours.
    silent_hours = models.JSONField(null=True, blank=True, default=default_silent_hours)

    objects = UserManager()

    USERNAME_FIELD = 'email'
    EMAIL_FIELD = 'email'
    REQUIRED_FIELDS = ['first_name', 'last_name']

    def __str__(self):
        return self.full_name or self.email or self.phone or self.id

    @property
    def full_name(self):
        return f'{self.first_name} {self.last_name}'.strip()

    @property
    def roles(self):
        return [role for role in self.ROLES if getattr(self, f'is_{role}')]

    def set_roles(self, roles):
        for role in self.ROLES:
            setattr(self, f'is_{role}', role in roles)

    @property
    def age(self):
        """Whole years old today, or None without a date of birth."""
        if self.birth_date is None:
            return None
        today = timezone.localdate()
        had_birthday = (today.month, today.day) >= (self.birth_date.month, self.birth_date.day)
        return today.year - self.birth_date.year - (0 if had_birthday else 1)

    @property
    def has_public_page(self):
        """Whether anyone can see their /player and /coach pages: only adult accounts whose date of birth shows
        they're old enough (settings.PUBLIC_PAGE_MIN_AGE), so no child has a public page."""
        min_age = settings.PUBLIC_PAGE_MIN_AGE
        if min_age is None:
            return True
        return self.type == User.Type.ADULT and self.age is not None and self.age >= min_age

    @property
    def can_have_profile_photo(self):
        """Whether they have a profile picture: not youth, unless settings.YOUTH_PROFILE_PHOTOS turns them on."""
        return self.type != User.Type.YOUTH or settings.YOUTH_PROFILE_PHOTOS

    def clean(self):
        super().clean()
        try:
            self.username = normalize_username(self.username)
        except ValidationError as e:
            raise ValidationError({'username': e.messages})
        if link_name_taken(self.username, exclude=self):
            raise ValidationError({'username': 'That username is taken.'})

    def save(self, *args, **kwargs):
        # Every change goes out to the phones that can see this user.
        with transaction.atomic():
            self.version = next_version()
            if kwargs.get('update_fields') is not None:
                kwargs['update_fields'] = {*kwargs['update_fields'], 'version'}
            super().save(*args, **kwargs)

    def to_json(self, full=True):
        data = {
            'id': self.id,
            'firstName': self.first_name,
            'lastName': self.last_name,
            'type': self.type,
            'roles': self.roles,
            'juniorCoach': self.is_junior_coach,
            'username': self.username,
            # Whether their /player and /coach pages are shown, so the website only links to pages that exist.
            'hasPage': self.has_public_page,
            # Only accounts trying out more than one sport show which they play.
            'sports': self.sports if self.has_beta(User.BetaFeature.MULTISPORT) else [],
        }
        if full:
            data |= {
                'email': self.email,
                'phone': self.phone,
                'emailVerified': self.email_verified,
                'phoneVerified': self.phone_verified,
                'claimed': self.claimed,
            }
            if self.type == User.Type.YOUTH:
                data |= {
                    'birthDate': self.birth_date.isoformat() if self.birth_date else None,
                    'canRsvp': self.can_rsvp,
                    # So their coaches and parents see the same features for them, like picking their sports.
                    'betaFeatures': self.beta_features,
                }
            data |= {
                # While it's turned off, and when it'll be deleted, if it will (milliseconds).
                'deactivated': not self.is_active,
                'deleteAfter': round(self.delete_after.timestamp() * 1000) if self.delete_after else None,
                'updatedAt': round(self.updated_at.timestamp() * 1000),
            }
        return data

    def own_json(self):
        """The account as its owner sees it, with what only they need, like their beta features and the leagues
        and organizations they run."""
        from leagues.models import League

        return self.to_json() | {
            # Everyone needs one; adults made before it was asked for add theirs once (PUT /api/auth/me/).
            'birthDate': self.birth_date.isoformat() if self.birth_date else None,
            'timezone': self.timezone or None,
            'calendarColors': self.calendar_colors,
            # Whether their coach page shows their email and phone number to people who are logged in.
            'coachPageEmail': self.coach_page_email,
            'coachPagePhone': self.coach_page_phone,
            'betaFeatures': self.beta_features,
            'leaguesRun': [{'slug': l.slug, 'name': l.name} for l in League.objects.filter(League.run_by(self)).distinct()],
            'organizationsRun': [
                {'id': s.organization_id, 'slug': s.organization.slug, 'name': s.organization.name}
                for s in self.organization_staff.filter(role='admin').select_related('organization')
            ],
            # For a youth: a new profile picture or Junior Coach request waiting for a parent.
            'photoWaiting': self.can_have_profile_photo and self.pending_photos.filter(status='pending').exists(),
            'juniorCoachWaiting': self.junior_coach_requests.filter(status='pending').exists(),
            # EveryGameHQ staff, who see the Reports page.
            'staff': self.is_moderator,
        }

    @property
    def answers_for_self(self):
        """Whether they sign up for events and RSVP themselves: adults always, youth when a parent lets them."""
        return self.type != User.Type.YOUTH or self.can_rsvp

    def has_beta(self, feature):
        return feature in self.beta_features

    def active_sports(self):
        """The sports they play or coach: what they picked, with the multi-sport beta, or otherwise basketball, the
        only sport everyone else sees."""
        if self.has_beta(User.BetaFeature.MULTISPORT) and self.sports:
            return self.sports
        return [BASKETBALL]


def public_json(user):
    """Who someone is, as anyone can see it. Youth players show only their last initial."""
    data = user.to_json(full=False)
    if user.type == User.Type.YOUTH and user.last_name:
        data['lastName'] = user.last_name[0] + '.'
    return data


class Link(SyncedModel):
    """A parent or guardian (manager) who can see and record for a player (member), and make choices for a youth.
    Parent here means anyone in the family who manages the player. Coaches aren't linked: who they coach is worked
    out from their teams and events (accounts/coaching.py)."""

    class Relationship(models.TextChoices):
        FATHER = 'father', 'Father'
        MOTHER = 'mother', 'Mother'
        STEPFATHER = 'stepfather', 'Stepfather'
        STEPMOTHER = 'stepmother', 'Stepmother'
        GUARDIAN = 'guardian', 'Guardian'
        GRANDFATHER = 'grandfather', 'Grandfather'
        GRANDMOTHER = 'grandmother', 'Grandmother'
        AUNT = 'aunt', 'Aunt'
        UNCLE = 'uncle', 'Uncle'
        OLDER_BROTHER = 'older_brother', 'Older brother'
        OLDER_SISTER = 'older_sister', 'Older sister'
        FAMILY_MEMBER = 'family_member', 'Family member'

    manager = models.ForeignKey(User, on_delete=models.CASCADE, related_name='member_links')
    member = models.ForeignKey(User, on_delete=models.CASCADE, related_name='manager_links')
    # How they're related, only to describe them: every relationship can do the same things. Empty for family who
    # haven't said yet (shown as parent or guardian).
    relationship = models.CharField(max_length=20, choices=Relationship.choices, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['manager', 'member'], condition=models.Q(deleted=False), name='unique_active_link'
            ),
        ]

    def __str__(self):
        return f'{self.manager} → {self.member}'

    def to_json(self):
        return {
            'id': self.id,
            'managerId': self.manager_id,
            'memberId': self.member_id,
            'relationship': self.relationship or None,
            'updatedAt': round(self.updated_at.timestamp() * 1000),
            'deleted': self.deleted,
        }


class GuardianRequest(models.Model):
    """A player under 19 asking someone to be their parent or guardian here, so that person can sign them up for
    coaching and events. Accepting links them to the player as a parent."""

    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        ACCEPTED = 'accepted', 'Accepted'
        DENIED = 'denied', 'Denied'
        # The player took it back before the person asked answered.
        CANCELED = 'canceled', 'Canceled'

    player = models.ForeignKey(User, on_delete=models.CASCADE, related_name='guardian_requests')
    parent = models.ForeignKey(User, on_delete=models.CASCADE, related_name='+')
    # Empty if the player didn't say.
    relationship = models.CharField(max_length=20, choices=Link.Relationship.choices, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    answered_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['player', 'parent'], condition=models.Q(status='pending'), name='unique_pending_guardian_request'
            ),
        ]

    def __str__(self):
        return f'{self.player} asks {self.parent} to be their {self.relationship} ({self.status})'

    def to_json(self):
        return {
            'id': self.id,
            'status': self.status,
            'player': self.player.to_json(full=False),
            'parent': self.parent.to_json(full=False),
            'relationship': self.relationship,
            'createdAt': round(self.created_at.timestamp() * 1000),
        }


class NotificationQuerySet(models.QuerySet):
    """New notifications are also emailed to the people who want them, once they're saved (accounts/notify.py)."""

    def create(self, **fields):
        made = super().create(**fields)
        self._send([made])
        return made

    def bulk_create(self, objs, *args, **kwargs):
        made = super().bulk_create(objs, *args, **kwargs)
        self._send(made)
        return made

    def _send(self, made):
        from .notify import send_later

        send_later([n.pk for n in made if n.pk])


class Notification(models.Model):
    """Something for a user to see on their Notifications page."""

    objects = NotificationQuerySet.as_manager()

    class Kind(models.TextChoices):
        # To whoever answers for the person tagged: accept or decline the tag, or report the photo.
        MEDIA_TAG = 'media_tag', 'Tagged in a photo or video'
        # To the person asked: a player wants them as their parent or guardian. They accept or deny it there.
        GUARDIAN_REQUEST = 'guardian_request', 'Parent or guardian request'
        # To the player: the parent or guardian answered.
        GUARDIAN_REQUEST_ANSWERED = 'guardian_request_answered', 'Parent or guardian request answered'
        # To a parent who already has an account: a coach or parent listed their email or phone as a youth's
        # parent's. They accept or decline it there, like opening the invite link.
        PARENT_INVITE = 'parent_invite', 'Parent invite'
        # To a youth's other parents and guardians: one of them removed the youth from their players.
        PARENT_REMOVED = 'parent_removed', 'Parent removed a youth'
        # To a parent or guardian: the player, now 18 with their own account, removed them. player is who.
        REMOVED_BY_PLAYER = 'removed_by_player', 'Player removed their parent'
        # To a player's family (or an adult player): about their league registration. They signed up, went on the
        # waitlist, were let in from it, were moved to another division, or were withdrawn by the league.
        LEAGUE_REGISTERED = 'league_registered', 'Registered for a league'
        LEAGUE_WAITLISTED = 'league_waitlisted', 'On a league waitlist'
        LEAGUE_LET_IN = 'league_let_in', 'Let in from a league waitlist'
        LEAGUE_MOVED = 'league_moved', 'Moved to another division'
        LEAGUE_WITHDRAWN = 'league_withdrawn', 'Withdrawn by the league'
        # To a player's family (or an adult player), when a league announces its teams: the player is on a team,
        # moved from old_team to team, or no longer on old_team.
        TEAM_PLACED = 'team_placed', 'Placed on a team'
        TEAM_MOVED = 'team_moved', 'Moved to another team'
        TEAM_UNPLACED = 'team_unplaced', 'Taken off a team'
        # To a team's coaches and manager: they're running team (once the league announces it), or a player joined
        # or left it after that.
        TEAM_COACHING = 'team_coaching', 'Running a team'
        TEAM_PLAYER_JOINED = 'team_player_joined', 'Player joined your team'
        TEAM_PLAYER_LEFT = 'team_player_left', 'Player left your team'
        # To a player's family (or an adult player): a coach asked them to join their team. They accept or decline
        # it there. To the team's head coaches: the invite was answered.
        TEAM_INVITE = 'team_invite', 'Asked to join a team'
        TEAM_INVITE_ANSWERED = 'team_invite_answered', 'Team invite answered'
        # To a league's admins: a team applied to play in a division. They approve or decline it there. To the
        # team's coaches: the league answered, or took the team out.
        TEAM_APPLICATION = 'team_application', 'Team applied to a league'
        TEAM_APPLICATION_ANSWERED = 'team_application_answered', 'League answered a team application'
        # To a team's families, adult players, and coaches: an event was added (or a series of them, to repeat), its
        # time or place changed, or it was canceled.
        TEAM_EVENT_ADDED = 'team_event_added', 'Team event added'
        TEAM_EVENT_CHANGED = 'team_event_changed', 'Team event changed'
        TEAM_EVENT_CANCELED = 'team_event_canceled', 'Team event canceled'
        # To a team's coaches and manager: someone added a photo or video to its page. They approve or decline it
        # there. To whoever added it: the answer.
        TEAM_MEDIA_SUBMITTED = 'team_media_submitted', 'Team photo to approve'
        TEAM_MEDIA_ANSWERED = 'team_media_answered', 'Team photo answered'
        # To a youth's parents: their child chose a new profile picture, or asked to be a Junior Coach. They approve
        # or decline it there. To the youth: the answer.
        PROFILE_PHOTO_REQUEST = 'profile_photo_request', 'Profile picture to approve'
        PROFILE_PHOTO_ANSWERED = 'profile_photo_answered', 'Profile picture answered'
        JUNIOR_COACH_REQUEST = 'junior_coach_request', 'Junior Coach request'
        JUNIOR_COACH_ANSWERED = 'junior_coach_answered', 'Junior Coach request answered'
        # To a coach: someone canceled a spot in an event they run. canceled_signup says who and when.
        EVENT_SIGNUP_CANCELED = 'event_signup_canceled', 'Event spot canceled'
        # To the families (or adult players) signed up for a coach's event: the coach canceled it, put it back on, or
        # changed when or where it is.
        EVENT_CANCELED = 'event_canceled', 'Event canceled'
        EVENT_RESTORED = 'event_restored', 'Canceled event back on'
        EVENT_CHANGED = 'event_changed', 'Event changed'
        # To a youth's parents: their child asked them to RSVP for a team event or sign them up for a coach's event.
        # They approve or decline it there. To the youth: the answer.
        EVENT_ASK = 'event_ask', 'Event RSVP or sign-up to approve'
        EVENT_ASK_ANSWERED = 'event_ask_answered', 'Event RSVP or sign-up answered'
        # To someone an organization's admin added to its staff. invited_by is who added them.
        ORGANIZATION_STAFF = 'organization_staff', "Added to an organization's staff"
        # To a coach an organization's admin put on one of its events, to run it or help.
        ORGANIZATION_EVENT_COACHING = 'organization_event_coaching', "Working an organization's event"
        # To the families of players a coach or organization coached in the last year: a message from them, or an
        # invite to one of their events. coach_message is what they sent. Only ones sent before these went by email
        # alone (outreach/views.py); there are no new ones.
        COACH_MESSAGE = 'coach_message', 'Message from a coach'
        EVENT_INVITE = 'event_invite', 'Invite to an event'
        # To whoever runs a team (its coaches and manager, and its admins), but not who reported it or whose it is: a
        # message in its chat (chat_message), or a photo or video on its page (team_media), was reported.
        TEAM_CHAT_REPORTED = 'team_chat_reported', "Message in your team's chat reported"
        TEAM_MEDIA_REPORTED = 'team_media_reported', "Photo on your team's page reported"
        # To someone who reported something: EveryGameHQ staff looked into it. Never what they decided.
        REPORT_REVIEWED = 'report_reviewed', 'Report reviewed'
        # To whoever sent a message (chat_message) or added a photo or video (media): EveryGameHQ removed it after it
        # was reported.
        MESSAGE_REMOVED = 'message_removed', 'Message removed by EveryGameHQ'
        MEDIA_REMOVED = 'media_removed', 'Photo or video removed by EveryGameHQ'

    class Answer(models.TextChoices):
        ACCEPTED = 'accepted'
        DECLINED = 'declined'

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='notifications')
    kind = models.CharField(max_length=30, choices=Kind.choices)
    media_tag = models.ForeignKey('gallery.MediaTag', on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    guardian_request = models.ForeignKey(
        GuardianRequest, on_delete=models.CASCADE, null=True, blank=True, related_name='+'
    )
    # For a parent invite: the invite (gone once it's answered, replaced, or no longer valid), who it's about and
    # from, and the parent's answer.
    parent_invite = models.ForeignKey('ParentInvite', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    youth = models.ForeignKey(User, on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    # Also who added someone to an organization's staff.
    invited_by = models.ForeignKey(User, on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    # For a parent who removed a youth: who it was. youth is the youth they removed.
    removed_by = models.ForeignKey(User, on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    registration = models.ForeignKey('leagues.Registration', on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    # For team news: the team, the team a player moved from or left, and the player.
    team = models.ForeignKey('teams.Team', on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    old_team = models.ForeignKey('teams.Team', on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    player = models.ForeignKey(User, on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    team_invite = models.ForeignKey('teams.TeamInvite', on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    team_application = models.ForeignKey('teams.TeamApplication', on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    team_event = models.ForeignKey('teams.TeamEvent', on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    # A change or cancellation of more than one event in a series: team_event's series, from team_event on.
    event_series = models.ForeignKey('scheduling.EventSeries', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    team_media = models.ForeignKey('teams.TeamMedia', on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    pending_photo = models.ForeignKey('PendingProfilePhoto', on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    junior_coach_request = models.ForeignKey('JuniorCoachRequest', on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    coach_event = models.ForeignKey('scheduling.CoachEvent', on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    canceled_signup = models.ForeignKey('scheduling.CanceledSignup', on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    event_ask = models.ForeignKey('EventAsk', on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    organization = models.ForeignKey('organizations.Organization', on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    coach_message = models.ForeignKey('outreach.CoachMessage', on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    chat_message = models.ForeignKey('messaging.Message', on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    media = models.ForeignKey('gallery.Media', on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    answer = models.CharField(max_length=10, choices=Answer.choices, blank=True)
    read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']

    def __str__(self):
        return f'{self.get_kind_display()} for {self.user}'

    def to_json(self):
        return {
            'id': self.id,
            'kind': self.kind,
            'read': self.read,
            'createdAt': round(self.created_at.timestamp() * 1000),
            'mediaTag': self.media_tag.to_json() if self.media_tag else None,
            'guardianRequest': self.guardian_request.to_json() if self.guardian_request else None,
            'parentInvite': self.parent_invite_json() if self.kind == self.Kind.PARENT_INVITE else None,
            'parentRemoved': (
                {'youth': self.youth.to_json(full=False), 'removedBy': self.removed_by.to_json(full=False)}
                if self.kind == self.Kind.PARENT_REMOVED else None
            ),
            'registration': self.registration.notice_json() if self.registration else None,
            'team': self.team.notice_json() if self.team else None,
            'oldTeam': self.old_team.notice_json() if self.old_team else None,
            'player': public_json(self.player) if self.player else None,
            'teamInvite': self.team_invite.to_json() if self.team_invite else None,
            'teamApplication': self.team_application.notice_json() if self.team_application else None,
            'teamEvent': self.team_event.notice_json() if self.team_event else None,
            # When the change was to more than one event in its series, from teamEvent on.
            'series': self.event_series.to_json() if self.event_series else None,
            'teamMedia': self.team_media.to_json() if self.team_media else None,
            'pendingPhoto': self.pending_photo.to_json() if self.pending_photo else None,
            'juniorCoachRequest': self.junior_coach_request.to_json() if self.junior_coach_request else None,
            'coachEvent': self.coach_event.notice_json() if self.coach_event else None,
            'canceledSignup': self.canceled_signup.to_json(self.user) if self.canceled_signup else None,
            'eventAsk': self.event_ask.to_json() if self.event_ask else None,
            'organizationStaff': self.organization_staff_json() if self.kind == self.Kind.ORGANIZATION_STAFF else None,
            # stopped: whether they stopped messages from whoever sent it since.
            'coachMessage': self.coach_message.to_json(self.user) | {'stopped': self.coach_message.stopped_by(self.user)}
            if self.coach_message else None,
            'chatMessage': self.chat_message_json() if self.chat_message else None,
            'media': {'id': self.media.id, 'kind': self.media.kind, 'caption': self.media.caption} if self.media else None,
        }

    def chat_message_json(self):
        """A message in a conversation, and which. Only whoever sent it is shown what it said."""
        m = self.chat_message
        team = m.conversation.team
        return {
            'id': m.id,
            'conversationId': m.conversation_id,
            'team': {'id': team.id, 'name': team.name} if team else None,
            'sender': public_json(m.sender) if m.sender and m.sender.is_active else None,
            'text': m.text if m.sender_id == self.user_id else '',
        }

    def organization_staff_json(self):
        """The organization they were added to, by whom, and their role now: None once they're off its staff."""
        org = self.organization
        role = org.staff.filter(user=self.user).values_list('role', flat=True).first()
        return {
            'organization': {'id': org.id, 'slug': org.slug, 'name': org.name},
            'addedBy': public_json(self.invited_by) if self.invited_by else None,
            'role': role,
        }

    def parent_invite_json(self):
        from .invites import still_good

        if self.answer:
            status = self.answer
        else:
            status = 'pending' if still_good(self.parent_invite) else 'expired'
        return {
            'id': self.parent_invite_id if status == 'pending' else None,
            'status': status,
            'youth': self.youth.to_json(full=False),
            'invitedBy': self.invited_by.to_json(full=False),
        }


class VerificationCode(models.Model):
    class Purpose(models.TextChoices):
        VERIFY_EMAIL = 'verify_email'
        LOGIN = 'login'

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='+')
    purpose = models.CharField(max_length=20, choices=Purpose.choices)
    # Where the code went, an email or a phone, so changing it makes the code useless.
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=16, blank=True)
    code_hash = models.CharField(max_length=128)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)


class LoginLink(models.Model):
    """A one-time link a parent sends their child (by email or iMessage) to log the child in on a device.
    Only a hash of the token is stored, so the database alone can't be used to log anyone in."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='+')
    created_by = models.ForeignKey(User, on_delete=models.CASCADE, related_name='+')
    token_hash = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()

    def __str__(self):
        return f'Login link for {self.user}'


class ParentInvite(models.Model):
    """An invite for a youth's parent or guardian to link their own account to the youth. It goes to an email
    or phone that the youth's coach or parent entered. A youth can have invites out to several addresses.
    Only a hash of the token is stored."""

    youth = models.ForeignKey(User, on_delete=models.CASCADE, related_name='+')
    invited_by = models.ForeignKey(User, on_delete=models.CASCADE, related_name='+')
    # Exactly one is set: where the invite went. Cancelling the invite deletes it.
    email = models.EmailField(null=True, blank=True)
    phone = models.CharField(max_length=16, null=True, blank=True)
    # How the inviter says they're related to the youth, given to their link when they accept. Empty if not said.
    relationship = models.CharField(max_length=20, choices=Link.Relationship.choices, blank=True)
    token_hash = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()

    def __str__(self):
        return f'Invite to {self.email or self.phone} for {self.youth}'


class ProfilePhoto(Photo):
    """A user's profile picture: a small JPEG or PNG. It's only sent along with things that show the person, like a
    team's roster, so photos of kids can't be looked up by id."""

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='photo')

    def __str__(self):
        return f'Photo of {self.user}'

    @classmethod
    def shown(cls):
        """The ones people see: youth's are left out while they're turned off (User.can_have_profile_photo)."""
        return cls.objects.all() if settings.YOUTH_PROFILE_PHOTOS else cls.objects.exclude(user__type=User.Type.YOUTH)


class PendingProfilePhoto(Photo):
    """A profile picture a youth chose for themselves, which one of their parents approves before it's used.
    Choosing another while one waits replaces it."""

    class Status(models.TextChoices):
        PENDING = 'pending', 'Waiting for a parent'
        APPROVED = 'approved', 'Approved'
        DECLINED = 'declined', 'Declined'
        REPLACED = 'replaced', 'Replaced by a newer one'

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='pending_photos')
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    answered_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f'Photo of {self.user} ({self.status})'

    def to_json(self):
        return {'id': self.id, 'status': self.status, 'youth': public_json(self.user), 'photo': self.url}


class JuniorCoachRequest(models.Model):
    """A youth of 16 or older asking their parents to let them be a Junior Coach."""

    class Status(models.TextChoices):
        PENDING = 'pending', 'Waiting for a parent'
        APPROVED = 'approved', 'Approved'
        DECLINED = 'declined', 'Declined'
        CANCELED = 'canceled', 'Canceled'

    youth = models.ForeignKey(User, on_delete=models.CASCADE, related_name='junior_coach_requests')
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    answered_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    answered_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at', '-id']

    def __str__(self):
        return f'{self.youth} asking to be a Junior Coach ({self.status})'

    def to_json(self):
        return {'id': self.id, 'status': self.status, 'youth': public_json(self.youth)}


class EventAsk(models.Model):
    """A youth whose parents answer for them (canRsvp off) asking a parent to RSVP for a team event, with the answer
    they want, or to sign them up for a coach's event. A parent approves or declines it from their notifications."""

    class Status(models.TextChoices):
        PENDING = 'pending', 'Waiting for a parent'
        APPROVED = 'approved', 'Approved'
        DECLINED = 'declined', 'Declined'
        CANCELED = 'canceled', 'Taken back'
        # A parent answered or signed them up on the event's page instead.
        ANSWERED = 'answered', 'Answered on the event page'

    youth = models.ForeignKey(User, on_delete=models.CASCADE, related_name='event_asks')
    # One or the other.
    team_event = models.ForeignKey('teams.TeamEvent', on_delete=models.CASCADE, null=True, blank=True, related_name='asks')
    coach_event = models.ForeignKey('scheduling.CoachEvent', on_delete=models.CASCADE, null=True, blank=True, related_name='asks')
    # For a team event: going, maybe, or not_going.
    answer = models.CharField(max_length=10, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    answered_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    answered_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at', '-id']
        constraints = [
            models.UniqueConstraint(
                fields=['youth', 'team_event'], condition=models.Q(status='pending'), name='unique_pending_team_event_ask'
            ),
            models.UniqueConstraint(
                fields=['youth', 'coach_event'], condition=models.Q(status='pending'), name='unique_pending_coach_event_ask'
            ),
        ]

    def __str__(self):
        return f'{self.youth} asking about {self.team_event or self.coach_event} ({self.status})'

    def over(self):
        """Whether its event was canceled or has started, so there's nothing left to answer."""
        event = self.team_event or self.coach_event
        return event.canceled or event.started()

    def to_json(self):
        event = self.coach_event
        status = 'over' if self.status == self.Status.PENDING and self.over() else self.status
        return {
            'id': self.id,
            'status': status,
            'youth': public_json(self.youth),
            'answer': self.answer or None,
            'teamEvent': self.team_event.notice_json() if self.team_event else None,
            'coachEvent': event.notice_json() if event else None,
            # Approving confirms the youth's age fits a coach's event, when we don't know their date of birth.
            'confirmAge': bool(event and (event.min_age is not None or event.max_age is not None) and not self.youth.birth_date),
        }


class SentEmail(models.Model):
    """Every email the server sends, or tried to send, recorded by the backends in accounts.mail."""

    class Type(models.TextChoices):
        VERIFY_EMAIL = 'verify_email', 'Verify email'
        LOGIN_CODE = 'login_code', 'Login code'
        # From before login codes, when added players claimed their account with a code and a password.
        CLAIM_ACCOUNT = 'claim_account', 'Claim account'
        PARENT_INVITE = 'parent_invite', 'Parent invite'
        # An event someone's going to was canceled, put back on, or changed when or where it is.
        EVENT_NEWS = 'event_news', 'Event canceled or changed'
        # Any other notification, for someone who's emailed about its kind right away.
        NOTIFICATION = 'notification', 'Notification'
        # A day's notifications in one email, for someone who chose a daily summary.
        DIGEST = 'digest', 'Daily summary'
        # A message or event invite a coach or organization sent by email from the Marketing page (outreach).
        COACH_MESSAGE = 'coach_message', 'Message from a coach'
        # Anything sent without saying what it is, like Django's own emails.
        OTHER = 'other', 'Other'

    class Status(models.TextChoices):
        SENT = 'sent', 'Sent'
        # While developing, emails are only printed in the runserver terminal.
        PRINTED = 'printed', 'Printed (not sent)'
        FAILED = 'failed', 'Failed'

    to = models.TextField()
    from_email = models.CharField(max_length=254)
    subject = models.CharField(max_length=998)
    body = models.TextField()
    # The HTML version, for emails that have one.
    html = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=Status.choices)
    email_type = models.CharField(max_length=20, choices=Type.choices, default=Type.OTHER)
    # The account whose action sent it, for analytics and to spot abuse. Empty when the system sent it on its
    # own, or for someone not logged in (like asking for a code to claim an account).
    triggered_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    error = models.TextField(blank=True)
    sent_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-sent_at']

    def __str__(self):
        return f'{self.subject} to {self.to}'


class SentText(models.Model):
    """Every text message the server sends, or tried to send, recorded by accounts.sms. Texts people send from
    their own phones, like parent invites, aren't here."""

    class Type(models.TextChoices):
        LOGIN_CODE = 'login_code', 'Login code'
        # An event someone's going to soon was canceled, put back on, or changed when or where it is.
        EVENT_NEWS = 'event_news', 'Event canceled or changed'
        # Anything sent without saying what it is.
        OTHER = 'other', 'Other'

    class Status(models.TextChoices):
        SENT = 'sent', 'Sent'
        # While developing without Twilio, texts are only printed in the runserver terminal.
        PRINTED = 'printed', 'Printed (not sent)'
        FAILED = 'failed', 'Failed'

    to = models.CharField(max_length=16)
    body = models.TextField()
    status = models.CharField(max_length=10, choices=Status.choices)
    text_type = models.CharField(max_length=20, choices=Type.choices, default=Type.OTHER)
    # The account whose action sent it, for analytics and to spot abuse. Empty for someone not logged in (like
    # asking for a login code).
    triggered_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    error = models.TextField(blank=True)
    sent_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-sent_at']

    def __str__(self):
        return f'{self.get_text_type_display()} to {self.to}'


class PendingDelivery(models.Model):
    """A text or email waiting to go out: a text held until someone's silent hours end, or a notification for their
    daily summary email. `manage.py send_pending`, run every few minutes, sends them once they're due."""

    class Kind(models.TextChoices):
        TEXT = 'text', 'Text after silent hours'
        DIGEST = 'digest', 'In the daily summary'

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='+')
    kind = models.CharField(max_length=10, choices=Kind.choices)
    # The accounts/notify.py category it's in, so changing what they get before it's sent still counts.
    category = models.CharField(max_length=30)
    # The text, or the summary's line about it.
    body = models.TextField()
    # The page it's about on the website, for the summary.
    link = models.CharField(max_length=500, blank=True)
    # What it's about, when it's a notification. Deleting the notification, as when a request is taken back, drops it.
    notification = models.ForeignKey(Notification, on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    # For news about an event: when it starts. A held text about an event that's started by then isn't sent.
    starts_at = models.DateTimeField(null=True, blank=True)
    send_at = models.DateTimeField(db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['send_at', 'id']
        verbose_name_plural = 'pending deliveries'

    def __str__(self):
        return f'{self.get_kind_display()} for {self.user}'


class PushDevice(models.Model):
    """A phone with the app that gets someone's notifications pushed to it (accounts/push.py). The app adds it after
    logging in and removes it when logging out. A phone belongs to whoever logged in on it last."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='push_devices')
    # Expo's push token for the app on that phone, like ExponentPushToken[xxxxxxxx].
    token = models.CharField(max_length=255, unique=True)
    platform = models.CharField(max_length=10, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at']

    def __str__(self):
        return f'{self.platform or "Phone"} for {self.user}'
