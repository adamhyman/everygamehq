"""Telling people about new messages: pushed to their phones, and emailed as they chose for the Messages category
(accounts/notify.py), unless they muted the conversation. Each conversation is emailed about once until they've read
it, and is one line in a daily summary however many messages it gets."""

import re

from accounts.models import PendingDelivery
from accounts.notify import CATEGORY, deliver, in_background, page, settings_note

from .models import Conversation, Member, Message
from .members import people_in

MESSAGES = CATEGORY['messages']
# How much of a message a push shows.
ALERT_LENGTH = 120
# How much of a message an email shows.
EMAIL_LENGTH = 2000


def path_of(conversation):
    return f'/messages/{conversation.id}'


def name_of(user):
    return (user.full_name if user else '') or 'Someone'


def title_for(conversation, viewer, people=None):
    """What a conversation is called, for this person: the other person's name, the group's name, or the team's."""
    if conversation.kind == Conversation.Kind.TEAM:
        return conversation.team.name
    if conversation.name:
        return conversation.name
    if conversation.player_id and conversation.player:
        return f"{conversation.player.full_name}'s parents and guardians"
    others = [u for u in (people if people is not None else people_in(conversation)) if u != viewer]
    if not others:
        return 'Just you'
    names = sorted(name_of(u) for u in others)
    if conversation.kind == Conversation.Kind.DIRECT:
        return names[0]
    return ', '.join(names[:3]) + (f' and {len(names) - 3} more' if len(names) > 3 else '')


def unread_before(user, message):
    """Whether this person already had messages waiting for them in the conversation before this one."""
    state = Member.objects.filter(conversation=message.conversation_id, user=user).first()
    earlier = Message.objects.filter(conversation=message.conversation_id, pk__lt=message.pk, removed_at__isnull=True)
    earlier = earlier.exclude(sender=user).filter(pk__gt=state.last_read if state else 0)
    return earlier.exists()


def tell(message):
    """Pushes and emails a new message to everyone in its conversation but whoever sent it, once it's saved."""
    in_background(lambda: tell_now(message.pk))


def tell_now(message_id):
    message = Message.objects.select_related('conversation__team', 'conversation__player', 'sender').get(pk=message_id)
    conversation, sender = message.conversation, message.sender
    people = people_in(conversation)
    states = {m.user_id: m for m in conversation.members.all()}
    text = re.sub(r'\s+', ' ', message.text).strip()
    path = path_of(conversation)
    link = page(path)
    for user, role in people.items():
        state = states.get(user.pk)
        if user == sender or (state and state.muted):
            continue
        # An organization's admins hear about a team's chat once they've opened it.
        if role == 'admin' and state is None:
            continue
        title = title_for(conversation, user, people)
        where = '' if conversation.kind == Conversation.Kind.DIRECT else f' in {title}'
        name = name_of(sender)
        # One email a conversation until they've read it, and one line in their daily summary.
        email = not unread_before(user, message) and not PendingDelivery.objects.filter(
            user=user, category=MESSAGES.key, link=link or '',
        ).exists()
        # Blank lines would split it into paragraphs of the email's layout, and a quote can't end in a link.
        quoted = '"' + re.sub(r'\n\s*\n+', '\n', message.text.strip())[:EMAIL_LENGTH] + '"'
        parts = [f'{name} wrote{where}:', quoted]
        if link:
            parts.append(f'Reply on EveryGameHQ: {link}')
        parts.append('To stop hearing about this conversation, open it and choose Mute.')
        parts.append(settings_note(MESSAGES))
        deliver(
            user, MESSAGES,
            subject=f'{name} sent you a message' if not where else f'{name} posted{where}',
            body='\n\n'.join(parts),
            line=f'New messages from {name}' if not where else f'New messages{where}',
            alert=f'{name}{where}: {text[:ALERT_LENGTH]}',
            link=link, path=path, email=email,
        )
