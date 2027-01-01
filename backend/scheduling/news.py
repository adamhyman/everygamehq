"""Emails, pushes, and texts about events people are going to: canceled, put back on, or changed when or where it is,
or their spot in one canceled by someone else.

They're told on their Notifications page too; these reach the people who aren't looking. People are emailed and
pushed to their phones, and also texted when the event starts within TEXT_WITHIN, since a change that close is the kind that sends someone to the
wrong place. They choose how on their notification settings (the "Event changes" category in accounts/notify.py),
which also holds texts until their silent hours end. They go out once the change is saved, in the background, so
telling a big team doesn't keep the coach waiting."""

from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from accounts import notify, sms
from accounts.models import Notification, SentEmail

from .times import clock, moment

# How soon an event has to start for news about it to be texted as well as emailed.
TEXT_WITHIN = timedelta(hours=24)

# The notifications that are emailed and texted too. Others, like a new event, are only on Notifications.
CANCELED = {Notification.Kind.TEAM_EVENT_CANCELED, Notification.Kind.EVENT_CANCELED}
CHANGED = {Notification.Kind.TEAM_EVENT_CHANGED, Notification.Kind.EVENT_CHANGED}
RESTORED = {Notification.Kind.EVENT_RESTORED}
SPOT_CANCELED = {Notification.Kind.EVENT_SPOT_CANCELED}
NEWS = CANCELED | CHANGED | RESTORED | SPOT_CANCELED


def when_where(event):
    """What changing is news about an event: when it starts and ends, and where. Saved before a change, to say what it
    was."""
    if hasattr(event, 'team_id'):
        place, address, arrive = event.location_name, event.address, event.arrive
    else:
        place, address, arrive = event.location.name, event.location.address, None
    return {
        'date': event.date, 'start': event.start, 'end': event.end, 'arrive': arrive, 'zone': event.zone(),
        'place': place, 'address': address,
    }


def tell(users, kind, event, series=None, before=None, spot=None):
    """Emails, and texts if it's soon, these people about a team's or coach's event, once the change is saved, as each
    of them chose. kind is the Notification.Kind they're told on Notifications; only NEWS goes out. series: the change
    was to more than one event in it, from event on. before: for a change, when_where(event) from before it. spot: for a
    canceled spot, its CanceledSignup."""
    # A change to something else, like a game's opponent, is only on Notifications.
    if kind not in NEWS or (before is not None and before == when_where(event)):
        return
    users = list(users)
    transaction.on_commit(lambda: notify.in_background(lambda: send_news(users, kind, event, series, before, spot)))


def send_news(users, kind, event, series, before, spot=None):
    """Sends each of these people the email, the push, and the text if the event starts soon, as they chose."""
    now = timezone.now()
    starts = [moment(event.date, event.start, event.zone())]
    if before:
        starts.append(moment(before['date'], before['start'], before['zone']))
    soon = not event.over() and any(s <= now + TEXT_WITHIN for s in starts) and sms.available()
    path = about(event)[2]
    for user in users:
        subject, body = email(user, kind, event, series, before, spot)
        notify.deliver(
            user, notify.EVENT_CHANGES, subject=subject, body=body, line=subject, link=notify.page(path),
            path=path, alert=news_line(user, kind, event, series, spot),
            text=text(user, kind, event, series, spot) if soon else None,
            # Whichever time someone might turn up for.
            starts_at=min(starts), email_type=SentEmail.Type.EVENT_NEWS,
        )


def about(event):
    """(who runs it, what it's called, its page on the website): like ("Tigers", "Practice", "/team-event/12")."""
    if hasattr(event, 'team_id'):
        return event.team.name, event.name(), f'/team-event/{event.id}'
    runner = event.organization.name if event.organization_id else (event.coach.full_name or 'Your coach')
    return runner, event.title, event.page_path()


def day(date):
    """Like "Sat, Dec 20"."""
    return f'{date:%a, %b} {date.day}'


def zone_note(w, user):
    """Like " (MST)", for someone who lives in another time zone than the event, or nothing."""
    if user.timezone == w['zone']:
        return ''
    return f' ({moment(w["date"], w["start"], w["zone"]).tzname()})'


def times(w, user):
    """Like "Sat, Dec 20, 5:30 PM to 7:00 PM (arrive by 5:15 PM)"."""
    arrive = f' (arrive by {clock(w["arrive"])})' if w['arrive'] is not None and w['arrive'] != w['start'] else ''
    return f'{day(w["date"])}, {clock(w["start"])} to {clock(w["end"])}{zone_note(w, user)}{arrive}'


def place(w):
    if w['place'] and w['address']:
        return f' at {w["place"]} ({w["address"]})'
    return f' at {w["place"] or w["address"]}' if w['place'] or w['address'] else ''


def spot_canceled(user, event, spot):
    """(who canceled it, whose spot it was) as this person reads it, like ("Pat Lee", "your"), ("Tigers", "Kim's"), or
    ("Kim", "their")."""
    who = about(event)[0] if spot.removed else spot.canceled_by.full_name or 'Your parent'
    if spot.person_id == user.id:
        return who, 'your'
    return who, 'their' if spot.canceled_by_id == spot.person_id else spot_of(user, spot)


def spot_of(user, spot):
    return 'your' if spot.person_id == user.id else f"{spot.person.first_name or 'your child'}'s"


def email(user, kind, event, series, before, spot=None):
    """(subject, body) of the email about it to this person."""
    runner, name, path = about(event)
    now = when_where(event)
    if kind in SPOT_CANCELED:
        who, whose = spot_canceled(user, event, spot)
        subject = f'Canceled: {spot_of(user, spot)} spot in {name} on {day(event.date)}' + (' and after' if series else '')
        news = f'{who} canceled {whose} spot in {name}, {times(now, user)}{place(now)}' + (', and every date after it.' if series else '.')
    elif series:
        from_on = f'{name}, every time from {day(event.date)} on'
        if kind in CANCELED:
            subject, news = f'Canceled: {runner} {name} from {day(event.date)} on', f'{runner} canceled {from_on}.'
        else:
            subject = f'Changed: {runner} {name} from {day(event.date)} on'
            news = f'{runner} changed {from_on}. Each is now {clock(now["start"])} to {clock(now["end"])}{zone_note(now, user)}{place(now)}.'
        # Several dates are best seen on the team's schedule.
        if hasattr(event, 'team_id'):
            path = f'/team/{event.team_id}'
    elif kind in CANCELED:
        subject, news = f'Canceled: {runner} {name} on {day(event.date)}', f'{runner} canceled {name}, {times(now, user)}{place(now)}.'
    elif kind in RESTORED:
        subject = f'Back on: {runner} {name} on {day(event.date)}'
        news = f'{runner} put {name} back on: {times(now, user)}{place(now)}. Everyone who was signed up still has their spot.'
    else:
        subject = f'Changed: {runner} {name} on {day(event.date)}'
        news = f'{runner} changed {name}. It\'s now {times(now, user)}{place(now)}.'
        if before:
            news += f'\n\nIt was {times(before, user)}{place(before)}.'
    lines = [news]
    if link := notify.page(path):
        lines.append(f'See it on EveryGameHQ: {link}')
    lines.append(notify.settings_note(notify.EVENT_CHANGES))
    return subject, '\n\n'.join(lines)


def relative_day(date, zone):
    """"today", "tomorrow", or like "on Sat, Dec 20", where the event is."""
    today = timezone.now().astimezone(moment(date, 0, zone).tzinfo).date()
    if date == today:
        return 'today'
    if date == today + timedelta(days=1):
        return 'tomorrow'
    return f'on {day(date)}'


def news_line(user, kind, event, series, spot=None):
    """What changed, in a sentence or two for a push or a text, like: Tigers changed Practice. Now tomorrow at 5:30 PM
    at Lincoln Gym."""
    runner, name, _ = about(event)
    now = when_where(event)
    on = f'{relative_day(event.date, now["zone"])} at {clock(event.start)}{zone_note(now, user)}'
    if kind in SPOT_CANCELED:
        who, whose = spot_canceled(user, event, spot)
        news = f'{who} canceled {whose} spot in {name} {on}' + (' and the times after it.' if series else '.')
    elif kind in CANCELED:
        news = f'{runner} canceled {name} {on}' + (' and the times after it.' if series else '.')
    elif kind in RESTORED:
        news = f'{runner} put {name} {on} back on.'
    else:
        where = f' at {now["place"]}' if now['place'] else ''
        news = f'{runner} changed {name}' + (' and the times after it' if series else '') + f'. Now {on}{where}.'
    return news


def text(user, kind, event, series, spot=None):
    """The text about it to this person: short, with a link to see more."""
    news = news_line(user, kind, event, series, spot)
    link = notify.page(about(event)[2])
    return f'EveryGameHQ: {news}' + (f' {link}' if link else '') + ' Reply STOP to opt out.'
