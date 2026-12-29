"""Who's told about reports. Whoever runs a team hears about reports in its chat and on its page, never who made them.
Staff get a push straight away for anything reported as a threat to someone's safety. Once staff deal with a report,
whoever made it hears that it was looked into, never what was decided, and whoever posted it hears if it was removed."""

from accounts import push
from accounts.models import Notification, User
from accounts.notify import in_background

from .reasons import Reason

K = Notification.Kind


def team_runners(team):
    """The team's coaches and manager, and its organization's and league's admins: active adults."""
    from messaging.members import team_admins

    staff = User.objects.filter(team_staff__team=team, is_active=True, type=User.Type.ADULT)
    return set(staff) | set(team_admins(team))


def tell_team(team, kind, leave_out, **about):
    """Tells whoever runs the team about a report, once each, except leave_out (who reported it, and whose it is)."""
    told = set(Notification.objects.filter(kind=kind, **about).values_list('user_id', flat=True))
    people = [u for u in team_runners(team) if u not in leave_out and u.pk not in told]
    Notification.objects.bulk_create(Notification(user=u, kind=kind, team=team, **about) for u in people)


def tell_staff(what):
    """Pushes a safety report to every staff member's phones, right away and with a sound, whatever their settings."""

    def send():
        for person in User.objects.filter(is_moderator=True, is_active=True):
            push.send_push(person, f"Safety report: {what}. Open Reports to look at it.", '/staff/reports')

    in_background(send)


def message_reported(message, reporter, reason):
    conversation = message.conversation
    if conversation.team_id:
        tell_team(conversation.team, K.TEAM_CHAT_REPORTED, {reporter, message.sender}, chat_message=message)
    if reason == Reason.SAFETY:
        where = f"{conversation.team.name}'s chat" if conversation.team_id else 'a conversation'
        tell_staff(f'a message in {where}')


def media_reported(media, reporter, reason):
    post = getattr(media, 'team_post', None)
    if post is not None:
        tell_team(post.team, K.TEAM_MEDIA_REPORTED, {reporter, media.uploaded_by}, team_media=post)
    if reason == Reason.SAFETY:
        tell_staff(f'a {media.kind}' + (f" on {post.team.name}'s page" if post else ''))


def person_reported(person, reason):
    if reason == Reason.SAFETY:
        tell_staff(f'{person.full_name or "someone"}, in a conversation')


def reviewed(reporters, removed_from=None, **about):
    """Tells each person who reported it that staff looked into it, and with removed_from, tells whoever posted it
    that EveryGameHQ removed it. about is chat_message= or media=."""
    Notification.objects.bulk_create(Notification(user=u, kind=K.REPORT_REVIEWED) for u in reporters if u.is_active)
    if removed_from is not None and removed_from.is_active:
        kind = K.MESSAGE_REMOVED if 'chat_message' in about else K.MEDIA_REMOVED
        Notification.objects.create(user=removed_from, kind=kind, **about)
