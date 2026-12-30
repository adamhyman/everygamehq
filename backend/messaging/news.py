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
    """What a conversation is called, for this person: the other person's name, the group's name, the team's, or for a
    conversation between an organization and someone, the organization's, or for its admins, that person's."""
    if conversation.kind == Conversation.Kind.TEAM:
        return conversation.team.name
    if conversation.kind == Conversation.Kind.ORGANIZATION:
        if conversation.person_id == viewer.pk:
            return conversation.organization.name
        return name_of(conversation.person) if conversation.person else 'Someone no longer on EveryGameHQ'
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
    conversation = message.conversation
    if conversation.kind == Conversation.Kind.ORGANIZATION and user.pk != conversation.person_id:
        # The organization's admins aren't waiting on what each other sent.
        earlier = earlier.filter(sender=conversation.person_id)
    return earlier.exists()


def tell(message):
    """Pushes and emails a new message to everyone in its conversation but whoever sent it, once it's saved."""
    in_background(lambda: tell_now(message.pk))


def tell_now(message_id):
    message = Message.objects.select_related(
        'conversation__team', 'conversation__player', 'conversation__organization', 'conversation__person', 'sender', 'poll', 'coach_message__organization',
        'coach_message__event__location', 'coach_message__sender',
    ).get(pk=message_id)
    conversation, sender, marketing = message.conversation, message.sender, message.coach_message
    people = people_in(conversation)
    states = {m.user_id: m for m in conversation.members.all()}
    text = re.sub(r'\s+', ' ', message.text).strip()
    path = path_of(conversation)
    link = page(path)
    poll = getattr(message, 'poll', None)
    options = [o.text for o in poll.options.all()] if poll else []
    organization = conversation.organization if conversation.kind == Conversation.Kind.ORGANIZATION else None
    # Sent for the organization, by one of its admins: the other admins aren't told, and it's from the organization.
    for_organization = organization is not None and message.sender_id != conversation.person_id
    for user, role in people.items():
        state = states.get(user.pk)
        if user == sender or (state and state.muted):
            continue
        if for_organization and user != conversation.person:
            continue
        # Admins hear about a team's chat once they've opened it.
        if role == 'admin' and state is None and conversation.kind == Conversation.Kind.TEAM:
            continue
        title = title_for(conversation, user, people)
        if organization:
            # To the organization's admins, it's to the organization.
            where = '' if for_organization else f' to {organization.name}'
        else:
            where = '' if conversation.kind == Conversation.Kind.DIRECT else f' in {title}'
        name = organization.name if for_organization else name_of(sender)
        # Blank lines would split it into paragraphs of the email's layout, and a quote can't end in a link.
        quoted = '"' + re.sub(r'\n\s*\n+', '\n', message.text.strip())[:EMAIL_LENGTH] + '"'
        headers = None
        if marketing:
            from outreach.views import marketing_notice

            # From the Marketing page: the email only says it's waiting on EveryGameHQ, and how to stop them.
            email = not unread_before(user, message) and not PendingDelivery.objects.filter(
                user=user, category=MESSAGES.key, link=link or '',
            ).exists()
            subject, body, headers = marketing_notice(marketing, user, link)
            line = f'New messages from {name}'
            alert = f'{name}: {text[:ALERT_LENGTH]}' if text else subject
            deliver(
                user, MESSAGES, subject=subject, body=body, line=line, alert=alert, link=link, path=path, email=email,
                headers=headers,
            )
            continue
        if poll:
            # A question waiting for their answer is always worth telling them about, as they chose.
            email = True
            parts = [f'{name} asked{where}:', quoted, '\n'.join(f'- {o}' for o in options)]
            if link:
                parts.append(f'Answer on EveryGameHQ: {link}')
            subject, line = f'{name} asked{where}: {text[:80]}', f'{name} asked{where}: {text[:ALERT_LENGTH]}'
            alert = line
        else:
            # One email a conversation until they've read it, and one line in their daily summary.
            email = not unread_before(user, message) and not PendingDelivery.objects.filter(
                user=user, category=MESSAGES.key, link=link or '',
            ).exists()
            parts = [f'{name} wrote{where}:', quoted]
            if link:
                parts.append(f'Reply on EveryGameHQ: {link}')
            subject = f'{name} sent you a message' if not where else f'{name} posted{where}'
            line = f'New messages from {name}' if not where else f'New messages{where}'
            alert = f'{name}{where}: {text[:ALERT_LENGTH]}'
        parts.append('To stop hearing about this conversation, open it and choose Mute.')
        parts.append(settings_note(MESSAGES))
        deliver(
            user, MESSAGES, subject=subject, body='\n\n'.join(parts), line=line, alert=alert,
            link=link, path=path, email=email,
        )
