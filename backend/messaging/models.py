"""Conversations between adults: coaches, parents and guardians, and adult players. Youth are never in them; their
parents and guardians get everything. A conversation is between two people, a group whose members are saved when it's
started (like a coach messaging all of a child's parents and guardians), or a team's chat, whose members are worked out
from its roster each time (members.py)."""

from django.conf import settings
from django.db import models


class Conversation(models.Model):
    class Kind(models.TextChoices):
        DIRECT = 'direct', 'Two people'
        GROUP = 'group', 'Group'
        TEAM = 'team', 'Team chat'

    kind = models.CharField(max_length=10, choices=Kind.choices)
    # For a team's chat.
    team = models.OneToOneField('teams.Team', on_delete=models.CASCADE, null=True, blank=True, related_name='chat')
    # For a group started as all of this player's parents and guardians: its name, unless it's given another.
    player = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    # A group's name, if its members gave it one.
    name = models.CharField(max_length=60, blank=True)
    # For two people: their ids, smaller first, like "4:9", so they have one conversation however it's started.
    pair = models.CharField(max_length=40, null=True, blank=True, unique=True)
    started_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    # For a team's chat: only the people who run the team post, and everyone else reads.
    coaches_only = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    # When its newest message was sent, for listing conversations newest first.
    last_message_at = models.DateTimeField(null=True, blank=True, db_index=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(kind='team', team__isnull=False) | (~models.Q(kind='team') & models.Q(team__isnull=True)),
                name='team_chats_have_a_team',
            ),
        ]

    def __str__(self):
        if self.team_id:
            return f'Team chat of {self.team}'
        return self.name or f'{self.get_kind_display()} {self.pk}'

    @staticmethod
    def pair_of(a, b):
        return ':'.join(str(pk) for pk in sorted([a.pk, b.pk]))


class Member(models.Model):
    """Someone in a conversation, and where they're up to in it. For two people and groups, the rows are who's in it.
    For a team's chat, who's in it comes from the team, and a row only keeps what they've read and whether they muted
    it, made the first time they open it."""

    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name='members')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='conversation_members')
    # The newest message they've seen.
    last_read = models.BigIntegerField(default=0)
    # Not pushed or emailed about its messages.
    muted = models.BooleanField(default=False)
    joined_at = models.DateTimeField(auto_now_add=True)
    # When they left a group. They no longer see it.
    left_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['conversation', 'user'], name='one_member_row_per_person')]

    def __str__(self):
        return f'{self.user} in {self.conversation}'


class Message(models.Model):
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name='messages')
    # Who wrote it. Kept when their account is deleted, without them.
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    text = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    # Removed messages show as removed, but what they said is kept, in case someone reported it.
    removed_at = models.DateTimeField(null=True, blank=True)
    removed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')

    class Meta:
        ordering = ['id']

    def __str__(self):
        return f'{self.sender}: {self.text[:40]}'


class Block(models.Model):
    """Someone who can't start conversations with this person, add them to groups, or message them one to one."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='message_blocks')
    blocked = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']
        constraints = [models.UniqueConstraint(fields=['user', 'blocked'], name='block_someone_once')]

    def __str__(self):
        return f'{self.user} blocks {self.blocked}'


class Report(models.Model):
    """Someone in a conversation reporting a message to EveryGameHQ, which looks at it in the admin."""

    message = models.ForeignKey(Message, on_delete=models.CASCADE, related_name='reports')
    reported_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    # When someone at EveryGameHQ dealt with it.
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at', '-id']
        constraints = [models.UniqueConstraint(fields=['message', 'reported_by'], name='report_a_message_once')]

    def __str__(self):
        return f'{self.reported_by} reported {self.message}'
