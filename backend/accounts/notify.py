"""What people are told outside EveryGameHQ, and when. Every notification is on the Notifications page; beyond that,
each kind of notification is in a category, and for each category people choose whether they're emailed, whether it's
pushed to their phones, and for event changes, whether they're texted.
Texts wait until their silent hours end, unless they're about an event that starts before then; pushes come right
away, but without a sound during silent hours. A youth's parents choose all this for them.

New notifications are emailed and pushed by send_notifications once they're saved (see NotificationQuerySet). News about events
is written by scheduling/news.py, which says what changed, and goes out through deliver like the rest. Held texts are
sent by send_due, from `manage.py send_pending`, which Render runs every 10 minutes."""

import logging
import threading
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import close_old_connections, transaction
from django.utils import timezone

from . import push, sms
from .mail import send
from .models import DEFAULT_TIMEZONE, Notification, PendingDelivery, PushDevice, SentEmail, SentText

logger = logging.getLogger(__name__)

# News about an event that starts this soon after someone's silent hours end is texted during them, if they let it.
URGENT_WITHIN = timedelta(hours=2)

DAY_MINUTES = 24 * 60

K = Notification.Kind


@dataclass(frozen=True)
class Category:
    key: str
    label: str
    about: str
    # Whether they're emailed unless they choose otherwise.
    email: bool
    kinds: frozenset
    # Whether they're texted unless they choose otherwise. None for categories that are never texted.
    text: bool | None = None


# In the order the settings page lists them.
CATEGORIES = (
    Category(
        'event_changes', 'Event changes',
        'An event you or your children are going to is canceled, put back on, or changes when or where it is, or someone '
        'else cancels your spot in it.',
        True,
        frozenset({
            K.TEAM_EVENT_CHANGED, K.TEAM_EVENT_CANCELED, K.EVENT_CHANGED, K.EVENT_CANCELED, K.EVENT_RESTORED,
            K.EVENT_SPOT_CANCELED,
        }),
        text=True,
    ),
    # Messages aren't notifications: messaging/news.py tells people about them through deliver. Marketing emails from
    # coaches and organizations aren't either: people choose for each sender in the Contact Center (outreach/contacts.py).
    Category(
        'messages', 'Messages',
        'Messages to you, in your groups, and in your team chats. You can mute any conversation.',
        True, frozenset(),
    ),
    Category('new_events', 'New events', 'A team you or your children are on adds an event.', False, frozenset({K.TEAM_EVENT_ADDED})),
    Category(
        'answers', 'Needs your answer',
        'Requests waiting for you, like someone asking you to be their parent or guardian, a tag in a photo, an invite '
        'to join a team, or your child asking you to RSVP.',
        True,
        frozenset({
            K.MEDIA_TAG, K.GUARDIAN_REQUEST, K.PARENT_INVITE, K.TEAM_INVITE, K.TEAM_APPLICATION,
            K.PROFILE_PHOTO_REQUEST, K.JUNIOR_COACH_REQUEST, K.EVENT_ASK,
        }),
    ),
    Category(
        'teams_leagues', 'Teams and leagues',
        'League sign-ups and waitlists, which team you or your children are on, and answers to team applications.',
        True,
        frozenset({
            K.LEAGUE_REGISTERED, K.LEAGUE_WAITLISTED, K.LEAGUE_LET_IN, K.LEAGUE_MOVED, K.LEAGUE_WITHDRAWN,
            K.TEAM_PLACED, K.TEAM_MOVED, K.TEAM_UNPLACED, K.TEAM_APPLICATION_ANSWERED,
        }),
    ),
    Category(
        'family', 'Your players and family',
        "Answers to what you asked, like accepting your request to be your parent or guardian, you or your child "
        "being signed up for an event, and changes to who manages your child's account.",
        False,
        frozenset({
            K.GUARDIAN_REQUEST_ANSWERED, K.PARENT_REMOVED, K.REMOVED_BY_PLAYER,
            K.PROFILE_PHOTO_ANSWERED, K.JUNIOR_COACH_ANSWERED, K.EVENT_ASK_ANSWERED,
            K.EVENT_SIGNED_UP,
        }),
    ),
    Category(
        'coaching', 'Coaching',
        'Spots canceled in events you run, players joining or leaving your teams, and being added to an organization '
        'or one of its events.',
        False,
        frozenset({
            K.TEAM_COACHING, K.TEAM_PLAYER_JOINED, K.TEAM_PLAYER_LEFT, K.TEAM_INVITE_ANSWERED, K.EVENT_SIGNUP_CANCELED,
            K.ORGANIZATION_STAFF, K.ORGANIZATION_EVENT_COACHING,
        }),
    ),
    Category(
        'reports', 'Reports',
        'Messages and photos reported on teams you run, word that EveryGameHQ looked into something you reported, and '
        'anything of yours EveryGameHQ removed.',
        True,
        frozenset({K.TEAM_CHAT_REPORTED, K.TEAM_MEDIA_REPORTED, K.REPORT_REVIEWED, K.MESSAGE_REMOVED, K.MEDIA_REMOVED}),
    ),
    Category(
        'photos', 'Team photos', "Photos and videos added to your teams' pages, and answers about the ones you added.",
        False, frozenset({K.TEAM_MEDIA_SUBMITTED, K.TEAM_MEDIA_ANSWERED}),
    ),
)
CATEGORY = {c.key: c for c in CATEGORIES}
KIND_CATEGORY = {kind: c for c in CATEGORIES for kind in c.kinds}
EVENT_CHANGES = CATEGORY['event_changes']
# Kinds whose news is already emailed some other way: event changes by scheduling/news.py, which says what changed,
# and parent invites by the invite itself (accounts/invites.py).
EMAILED_ELSEWHERE = EVENT_CHANGES.kinds | {K.PARENT_INVITE}


def emails_on(user, category):
    """Whether they're emailed about this category."""
    chosen = (user.notification_settings or {}).get('email', {}).get(category.key)
    return chosen if isinstance(chosen, bool) else category.email


def texts_on(user, category):
    if category.text is None:
        return False
    chosen = (user.notification_settings or {}).get('text', {}).get(category.key)
    return chosen if isinstance(chosen, bool) else category.text


def pushes_on(user, category):
    """Whether this category is pushed to their phones: unless they turned it off."""
    chosen = (user.notification_settings or {}).get('push', {}).get(category.key)
    return chosen if isinstance(chosen, bool) else True


def parse_settings(value, current):
    """current with the choices in value changed, like {"email": {"answers": false}, "text": {"event_changes": false},
    "push": {"photos": false}}. Raises ValidationError."""
    if not isinstance(value, dict) or set(value) - {'email', 'text', 'push'}:
        raise ValidationError('Choose how you get each kind of notification.')
    merged = {key: dict((current or {}).get(key, {})) for key in ('email', 'text', 'push')}
    for key, on in value.get('email', {}).items():
        if key not in CATEGORY or not isinstance(on, bool):
            raise ValidationError('Choose whether to get emails.')
        merged['email'][key] = on
    for key, on in value.get('text', {}).items():
        if key not in CATEGORY or CATEGORY[key].text is None:
            raise ValidationError('Only event changes can be texted.')
        if not isinstance(on, bool):
            raise ValidationError('Choose whether to get texts.')
        merged['text'][key] = on
    for key, on in value.get('push', {}).items():
        if key not in CATEGORY or not isinstance(on, bool):
            raise ValidationError('Choose whether to get app notifications.')
        merged['push'][key] = on
    return merged


def _minutes(value):
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value < DAY_MINUTES:
        raise ValidationError('Choose a time for silent hours to start and end.')
    return value


def _window(value):
    if not isinstance(value, dict):
        raise ValidationError('Choose a time for silent hours to start and end.')
    start, end = _minutes(value.get('start')), _minutes(value.get('end'))
    if start == end:
        raise ValidationError('Silent hours have to end at a different time than they start.')
    return {'start': start, 'end': end}


def parse_silent_hours(value):
    """Silent hours from {start, end, weekend, urgent}, or None for none. start and end are minutes after midnight;
    one that ends earlier than it starts runs overnight. weekend: other times for Friday and Saturday nights, or
    None for the same every night. urgent: whether news about an event starting before they end, or soon after, is
    texted anyway. Raises ValidationError."""
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) - {'start', 'end', 'weekend', 'urgent'}:
        raise ValidationError('Choose when silent hours start and end.')
    urgent = value.get('urgent', True)
    if not isinstance(urgent, bool):
        raise ValidationError('Choose whether urgent event changes are texted during silent hours.')
    weekend = value.get('weekend')
    return _window(value) | {'weekend': None if weekend is None else _window(weekend), 'urgent': urgent}


def settings_json(user, can_change):
    """How someone is told about notifications, for their settings page. can_change: whether the person looking can
    change it, which a youth can't."""
    return {
        # Whose they are, for a parent looking at their child's.
        'firstName': user.first_name,
        'categories': [
            {
                'key': c.key, 'label': c.label, 'about': c.about, 'email': emails_on(user, c),
                'text': texts_on(user, c) if c.text is not None else None, 'push': pushes_on(user, c),
            }
            for c in CATEGORIES
        ],
        'silentHours': user.silent_hours,
        'timezone': user.timezone or DEFAULT_TIMEZONE,
        'canChange': can_change,
        # Where emails and texts go. Only verified ones get them.
        'email': user.email,
        'emailVerified': user.email_verified,
        'phone': user.phone,
        'phoneVerified': user.phone_verified,
        # How many phones get their pushes: ones they've logged in to the app on and let it send notifications.
        'pushDevices': PushDevice.objects.filter(user=user).count(),
    }


def zone_of(user):
    try:
        return ZoneInfo(user.timezone or DEFAULT_TIMEZONE)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo(DEFAULT_TIMEZONE)


def _at(day, minutes, zone):
    return datetime.combine(day, time(), tzinfo=zone) + timedelta(minutes=minutes)


def silent_until(user, now):
    """When their silent hours end, if it's during them now, or None."""
    hours = user.silent_hours
    if not hours:
        return None
    zone = zone_of(user)
    today = now.astimezone(zone).date()
    # Silent hours that started last night may still be going.
    for night in (today - timedelta(days=1), today):
        window = hours['weekend'] if hours.get('weekend') and night.weekday() in (4, 5) else hours
        start = _at(night, window['start'], zone)
        end = _at(night + timedelta(days=1) if window['end'] <= window['start'] else night, window['end'], zone)
        if start <= now < end:
            return end
    return None


def page(path):
    """The website address for a path, or None when there's no website set up."""
    return f'{settings.WEB_APP_URL}{path}' if settings.WEB_APP_URL and path else None


def settings_note(category, what='emails'):
    """The end of an email: why they got it and where to change that."""
    link = page('/account/notifications')
    where = f'your notification settings: {link}' if link else 'your notification settings on the Account page.'
    return f'You get these {what} about {category.label.lower()}. To change what you get, go to {where}'


def deliver(user, category, *, subject, body, line, link=None, text=None, path=None, alert=None, starts_at=None,
            notification=None,
            email=True, email_type=SentEmail.Type.NOTIFICATION, headers=None):
    """Emails this person about something, pushes it to their phones, and texts them, now or once their silent hours
    end, as they chose for its category. subject and body are the email, line how the push says it, and link its page
    (path on the website, which the push opens). alert: what the push says instead, if not line. text is the text, for
    news that's texted, and starts_at when the event it's about starts. email: False when it's emailed some other way.
    headers: extra headers for the email.
    Nothing goes to an email or phone they haven't verified. Sending failures are logged, and saved with the sent emails
    and texts."""
    if not user.is_active:
        return
    now = timezone.now()
    until = silent_until(user, now)
    # News about an event starting before they'd see it in the morning can't wait, unless they said it can.
    urgent = bool(until and starts_at and starts_at <= until + URGENT_WITHIN and user.silent_hours.get('urgent', True))
    if pushes_on(user, category):
        try:
            push.send_push(user, alert or line, path, quiet=bool(until) and not urgent)
        except Exception:
            logger.exception('Push to %s failed', user)
    if email and user.email and user.email_verified and emails_on(user, category):
        try:
            send(subject, body, user.email, email_type, headers=headers)
        except Exception:
            logger.exception('Email to %s failed', user.email)
    if text and user.phone and user.phone_verified and texts_on(user, category) and sms.available():
        if until and not urgent:
            PendingDelivery.objects.create(
                user=user, kind=PendingDelivery.Kind.TEXT, category=category.key, body=text, link=link or '',
                notification=notification, starts_at=starts_at, send_at=until,
            )
        else:
            try:
                # Only event changes are texted.
                sms.send_text(user.phone, text, SentText.Type.EVENT_NEWS)
            except Exception:
                logger.exception('Text to %s failed', user.phone)


def in_background(work):
    """Runs work in a thread of its own, so a request doesn't wait on emails and texts. Tests run it right away."""
    if settings.TESTING:
        work()
        return

    def run():
        try:
            work()
        except Exception:
            logger.exception('Sending notifications failed')
        finally:
            close_old_connections()

    threading.Thread(target=run, daemon=True).start()


def send_later(ids):
    """Emails and pushes about these new notifications, once they're saved."""
    if ids:
        transaction.on_commit(lambda: in_background(lambda: send_notifications(ids)))


def send_notifications(ids):
    """Emails each person about these notifications and pushes them to their phones, as they chose. News about events is sent by scheduling/news.py instead, which says what changed."""
    pushed_to = set(PushDevice.objects.filter(user__notifications__pk__in=ids).values_list('user_id', flat=True))
    for n in Notification.objects.filter(pk__in=ids).select_related('user'):
        category = KIND_CATEGORY.get(n.kind)
        if category is None or n.kind in EVENT_CHANGES.kinds:
            continue
        user = n.user
        emailed = n.kind not in EMAILED_ELSEWHERE and user.email and user.email_verified and emails_on(user, category)
        pushed = user.pk in pushed_to and pushes_on(user, category)
        if not user.is_active or not (emailed or pushed):
            continue
        try:
            said = describe(n)
            if not said:
                continue
            line, path = said
            link = page(path)
            parts = [line] + ([f'See it on EveryGameHQ: {link}'] if link else [])
            deliver(
                user, category, subject=line, body='\n\n'.join([*parts, settings_note(category)]), line=line,
                link=link, path=path, notification=n, email=bool(emailed),
            )
        except Exception:
            logger.exception('Sending notification %s failed', n.pk)


def send_due(now=None):
    """Sends the held texts that are due, as people want them now. Returns how many were sent."""
    now = now or timezone.now()
    with transaction.atomic():
        due = list(
            PendingDelivery.objects.select_for_update(skip_locked=True, of=('self',))
            .filter(send_at__lte=now).select_related('user')
        )
        # Taken off the list before sending, so a run that starts while this one is sending doesn't send them twice.
        PendingDelivery.objects.filter(pk__in=[d.pk for d in due]).delete()
    texts = 0
    for d in due:
        user = d.user
        # About an event that's started by now, it's too late to help.
        if d.starts_at and d.starts_at <= now:
            continue
        if user.is_active and user.phone and user.phone_verified and texts_on(user, CATEGORY[d.category]):
            try:
                sms.send_text(user.phone, d.body, SentText.Type.EVENT_NEWS)
                texts += 1
            except Exception:
                logger.exception('Text to %s failed', user.phone)
    return texts


# What each notification says, for emails, like the Notifications page says it.

def _name(person):
    return f'{person["firstName"]} {person["lastName"]}'.strip() or 'Someone'


def _first(person):
    return person['firstName'] or _name(person)


def _day(date):
    return f'{date:%a, %b} {date.day}'


def _team_link(team):
    return f'/team/{team["id"]}'


def describe(n):
    """(what it says, the path of its page on the website) for a notification, or None if there's nothing to say,
    like a tag on a photo that's been deleted. Not for news about events, which scheduling/news.py writes."""
    from scheduling.news import about
    from scheduling.times import clock

    j = n.to_json()
    user = n.user
    inbox = '/notifications'

    def you_or(person, you='You'):
        return you if person['id'] == user.id else _first(person)

    def accepted(status):
        return 'accepted' if status == 'accepted' else 'turned down'

    if n.kind == K.REPORT_REVIEWED:
        return "We looked into what you reported. Thanks for telling us.", inbox
    if n.kind == K.MEDIA_REMOVED and n.media:
        return f'EveryGameHQ removed your {n.media.kind} after it was reported.', inbox
    if (chat := n.chat_message) and n.kind in (K.TEAM_CHAT_REPORTED, K.MESSAGE_REMOVED):
        where = f"{chat.conversation.team.name}'s chat" if chat.conversation.team_id else 'a conversation'
        if n.kind == K.MESSAGE_REMOVED:
            return f'EveryGameHQ removed your message in {where} after it was reported.', f'/messages/{chat.conversation_id}'
        who = chat.sender.full_name if chat.sender and chat.sender.is_active else 'someone'
        return f"A message from {who} in {where} was reported. EveryGameHQ will look into it.", f'/messages/{chat.conversation_id}'
    if n.kind == K.TEAM_MEDIA_REPORTED and (tm := n.team_media):
        return f"A {tm.media.kind} on {tm.team.name}'s page was reported. It's hidden while EveryGameHQ looks into it.", _team_link({'id': tm.team_id})
    if g := j['guardianRequest']:
        if n.kind == K.GUARDIAN_REQUEST:
            return f'{_name(g["player"])} asked you to be their parent or guardian on EveryGameHQ.', inbox
        return f'{_name(g["parent"])} {accepted(g["status"])} your request to be your parent or guardian.', inbox
    if p := j['parentInvite']:
        return f'{_name(p["invitedBy"])} added {_name(p["youth"])} to EveryGameHQ and listed you as their parent.', inbox
    if removed := j['parentRemoved']:
        return f'{_name(removed["removedBy"])} removed your child {_name(removed["youth"])} from their players.', inbox
    if n.kind == K.REMOVED_BY_PLAYER and j['player']:
        return f'{_name(j["player"])} removed you as their parent or guardian.', inbox

    if reg := j['registration']:
        yours = reg['player']['id'] == user.id
        player = you_or(reg['player'])
        them = 'you' if yours else player
        is_ = 'are' if yours else 'is'
        whose = 'your' if yours else f"{player}'s"
        league, division, season = reg['league']['name'], reg['division'], reg['season']
        path = f'/league/{reg["league"]["slug"]}'
        said = {
            K.LEAGUE_REGISTERED: f'{player} {is_} signed up for {division} in {league} {season}.',
            K.LEAGUE_WAITLISTED: f'{division} in {league} {season} is full, so {them} {is_} on its waitlist.',
            K.LEAGUE_LET_IN: f'A spot opened: {player} {is_} now signed up for {division} in {league} {season}.',
            K.LEAGUE_MOVED: f'{league} moved {them} to {division} for {season}.',
            K.LEAGUE_WITHDRAWN: f'{league} withdrew {whose} sign-up for {season}.',
        }.get(n.kind)
        return (said, path) if said else None

    if pic := j['pendingPhoto']:
        if n.kind == K.PROFILE_PHOTO_REQUEST:
            return f"Your child {_first(pic['youth'])} chose a new profile picture. It's used once you approve it.", inbox
        if pic['status'] == 'approved':
            return 'Your parent approved your new profile picture.', inbox
        return "Your parent didn't approve your new profile picture.", inbox
    if junior := j['juniorCoachRequest']:
        if n.kind == K.JUNIOR_COACH_REQUEST:
            return f'Your child {_first(junior["youth"])} asked to be a Junior Coach.', inbox
        if junior['status'] == 'approved':
            return "Your parent approved: you're a Junior Coach.", inbox
        return "Your parent didn't approve you being a Junior Coach for now.", inbox

    if ask := n.event_ask:
        event = ask.team_event or ask.coach_event
        if not event:
            return None
        runner, name, path = about(event)
        approved = ask.status == 'approved'
        if n.kind == K.EVENT_ASK:
            kid = ask.youth.first_name or ask.youth.full_name
            if ask.team_event:
                return f'Your child {kid} asked you to RSVP for {name} ({runner}) on {_day(event.date)}.', inbox
            return f'Your child {kid} asked you to sign them up for {name} on {_day(event.date)}.', inbox
        if ask.team_event:
            said = f"Your parent OK'd your answer for {name}." if approved else f"Your parent didn't OK your answer for {name}."
        else:
            said = f'Your parent signed you up for {name}.' if approved else f"Your parent didn't sign you up for {name}."
        return said, path

    if inv := j['teamInvite']:
        team = inv['team']['name']
        if n.kind == K.TEAM_INVITE:
            who = you_or(inv['player'], 'you')
            return f'{_name(inv["invitedBy"])} asked {who} to join {team}.', inbox
        if inv['status'] == 'accepted':
            return f'{_first(inv["player"])} joined {team}.', _team_link(inv['team'])
        return f"{_first(inv['player'])} won't be joining {team}.", _team_link(inv['team'])

    if app := j['teamApplication']:
        team, league = app['team']['name'], app['league']['name']
        where = f'{app["division"]} in {league} {app["season"]}'
        if n.kind == K.TEAM_APPLICATION:
            return f'{team} applied to play in {where}.', inbox
        said = {
            'approved': f'{league} approved {team} to play in {where}.',
            'declined': f"{league} declined {team}'s application to {where}.",
        }.get(app['status'], f'{league} took {team} out of {where}.')
        return said, _team_link(app['team'])

    if tm := j['teamMedia']:
        team, kind = tm['team']['name'], tm['media']['kind']
        if n.kind == K.TEAM_MEDIA_SUBMITTED:
            return f'{_name(tm["media"]["uploadedBy"])} added a {kind} to {team}. It shows to the team once you approve it.', inbox
        if tm['status'] == 'approved':
            return f"Your {kind} is on {team}'s page.", _team_link(tm['team'])
        return f"A coach of {team} didn't approve your {kind} for the team's page.", _team_link(tm['team'])

    if n.kind == K.TEAM_EVENT_ADDED and (event := n.team_event):
        if event.series_id:
            until = event.series.until
            return f'{event.team.name} added {event.name()}, repeating from {_day(event.date)} through {_day(until)}.', _team_link({'id': event.team_id})
        return f'{event.team.name} added {event.name()}: {_day(event.date)} at {clock(event.start)}.', f'/team-event/{event.id}'

    if n.kind.startswith('team_') and n.kind not in EVENT_CHANGES.kinds:
        team, old, player = j['team'], j['oldTeam'], j['player']
        who = you_or(player) if player else ''
        is_ = 'are' if who == 'You' else 'is'
        said = {
            K.TEAM_PLACED: team and f'{who} {is_} on {team["name"]}.',
            K.TEAM_MOVED: team and old and f'{who} moved from {old["name"]} to {team["name"]}.',
            K.TEAM_UNPLACED: old and f'{who} {is_} no longer on {old["name"]}.',
            K.TEAM_COACHING: team and f"You're helping run {team['name']}.",
            K.TEAM_PLAYER_JOINED: team and f'{who} joined {team["name"]}.',
            K.TEAM_PLAYER_LEFT: team and f'{who} left {team["name"]}.',
        }.get(n.kind)
        return (said, _team_link(team) if team else inbox) if said else None

    if (event := n.coach_event) and n.kind in (K.EVENT_SIGNUP_CANCELED, K.ORGANIZATION_EVENT_COACHING):
        runner, name, path = about(event)
        on = f'{_day(event.date)} at {clock(event.start)}'
        if n.kind == K.ORGANIZATION_EVENT_COACHING:
            return f'{runner} put you on {name}, {on}.', path
        if c := j['canceledSignup']:
            whose = 'their' if c['canceledBy'] == c['name'] else f"{c['name']}'s"
            return f'{c["canceledBy"]} canceled {whose} spot in {name}, {on}.', path
        return None

    if n.kind == K.EVENT_SIGNED_UP and (event := n.coach_event):
        runner, name, path = about(event)
        on = f'{_day(event.date)} at {clock(event.start)}'
        if n.event_series:
            on = f'every date from {on}, through {_day(n.event_series.until)}'
        if n.invited_by_id == n.player_id:
            return f'{_name(j["signedUpBy"])} signed up for {name} with {runner}: {on}.', path
        return f'{_name(j["signedUpBy"])} signed {you_or(j["player"], "you")} up for {name} with {runner}: {on}.', path

    if os_ := j['organizationStaff']:
        org = os_['organization']
        if not os_['role']:
            return None
        by = _name(os_['addedBy']) if os_['addedBy'] else 'Someone'
        role = 'an admin' if os_['role'] == 'admin' else 'a coach'
        path = f'/org/{org["slug"]}' if org['slug'] else f'/orgs/{org["id"]}'
        return f'{by} added you to {org["name"]} as {role}.', path

    if (tag := j['mediaTag']) and tag.get('media'):
        whom = 'you' if tag['person']['id'] == user.id else f'your child {_first(tag["person"])}'
        return f'{_name(tag["taggedBy"])} tagged {whom} in a {tag["media"]["kind"]}.', inbox
    return None
