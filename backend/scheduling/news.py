"""Emails and texts about events people are going to: canceled, put back on, or changed when or where it is.

They're told on their Notifications page too; these reach the people who aren't looking. Everyone is emailed at a
verified email, and also texted at a verified phone when the event starts within TEXT_WITHIN, since a change that
close is the kind that sends someone to the wrong place. Either can be turned off on the Account page. They go out
once the change is saved, in the background, so telling a big team doesn't keep the coach waiting."""

import logging
import threading
from datetime import timedelta

from django.conf import settings
from django.db import close_old_connections, transaction
from django.utils import timezone

from accounts import sms
from accounts.mail import send
from accounts.models import Notification, SentEmail, SentText

from .times import clock, moment

logger = logging.getLogger(__name__)

# How soon an event has to start for news about it to be texted as well as emailed.
TEXT_WITHIN = timedelta(hours=48)

# The notifications that are emailed and texted too. Others, like a new event, are only on Notifications.
CANCELED = {Notification.Kind.TEAM_EVENT_CANCELED, Notification.Kind.EVENT_CANCELED}
CHANGED = {Notification.Kind.TEAM_EVENT_CHANGED, Notification.Kind.EVENT_CHANGED}
RESTORED = {Notification.Kind.EVENT_RESTORED}
NEWS = CANCELED | CHANGED | RESTORED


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


def tell(users, kind, event, series=None, before=None):
    """Emails, and texts if it's soon, these people about a team's or coach's event, once the change is saved. kind is
    the Notification.Kind they're told on Notifications; only NEWS goes out. series: the change was to more than one
    event in it, from event on. before: for a change, when_where(event) from before it."""
    # A change to something else, like a game's opponent, is only on Notifications.
    if kind not in NEWS or (before is not None and before == when_where(event)):
        return
    users = list(users)
    transaction.on_commit(lambda: in_background(lambda: deliver(messages(users, kind, event, series, before))))


def in_background(work):
    def run():
        try:
            work()
        finally:
            close_old_connections()

    threading.Thread(target=run, daemon=True).start()


def deliver(outgoing):
    """Sends each email and text, carrying on past any that fail. Failures are saved with the sent emails and texts."""
    for channel, to, subject, body in outgoing:
        try:
            if channel == 'email':
                send(subject, body, to, SentEmail.Type.EVENT_NEWS)
            else:
                sms.send_text(to, body, SentText.Type.EVENT_NEWS)
        except Exception:
            logger.exception('Event news to %s failed', to)


def messages(users, kind, event, series, before):
    """[(channel, to, subject, body)]: an email to each of these people who wants them, and a text to each who wants
    them if the event starts soon."""
    now = timezone.now()
    starts = [moment(event.date, event.start, event.zone())]
    if before:
        starts.append(moment(before['date'], before['start'], before['zone']))
    soon = not event.over() and any(s <= now + TEXT_WITHIN for s in starts) and sms.available()
    outgoing = []
    for user in users:
        if not user.is_active:
            continue
        if user.email and user.email_verified and user.event_news_email:
            subject, body = email(user, kind, event, series, before)
            outgoing.append(('email', user.email, subject, body))
        if soon and user.phone and user.phone_verified and user.event_news_text:
            outgoing.append(('text', user.phone, None, text(user, kind, event, series)))
    return outgoing


def about(event):
    """(who runs it, what it's called, its page on the website): like ("Tigers", "Practice", "/team-event/12")."""
    if hasattr(event, 'team_id'):
        return event.team.name, event.name(), f'/team-event/{event.id}'
    runner = event.organization.name if event.organization_id else (event.coach.full_name or 'Your coach')
    return runner, event.title, event.page_path()


def page(path):
    return f'{settings.WEB_APP_URL}{path}' if settings.WEB_APP_URL else None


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


def email(user, kind, event, series, before):
    """(subject, body) of the email about it to this person."""
    runner, name, path = about(event)
    now = when_where(event)
    if series:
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
    if link := page(path):
        lines.append(f'See it on EveryGameHQ: {link}')
    account = page('/account')
    lines.append(
        'You get these emails when an event you or your children are going to is canceled or changed. '
        + (f'To stop them, turn them off on your Account page: {account}' if account else 'To stop them, turn them off on your Account page.')
    )
    return subject, '\n\n'.join(lines)


def relative_day(date, zone):
    """"today", "tomorrow", or like "on Sat, Dec 20", where the event is."""
    today = timezone.now().astimezone(moment(date, 0, zone).tzinfo).date()
    if date == today:
        return 'today'
    if date == today + timedelta(days=1):
        return 'tomorrow'
    return f'on {day(date)}'


def text(user, kind, event, series):
    """The text about it to this person: short, with a link to see more."""
    runner, name, path = about(event)
    now = when_where(event)
    on = f'{relative_day(event.date, now["zone"])} at {clock(event.start)}{zone_note(now, user)}'
    if kind in CANCELED:
        news = f'{runner} canceled {name} {on}' + (' and the times after it.' if series else '.')
    elif kind in RESTORED:
        news = f'{runner} put {name} {on} back on.'
    else:
        where = f' at {now["place"]}' if now['place'] else ''
        news = f'{runner} changed {name}' + (' and the times after it' if series else '') + f'. Now {on}{where}.'
    link = page(path)
    return f'EveryGameHQ: {news}' + (f' {link}' if link else '') + ' Reply STOP to opt out.'
