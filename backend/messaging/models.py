"""Conversations between adults: coaches, parents and guardians, and adult players. Youth are never in them; their
parents and guardians get everything. A conversation is between two people, a group whose members are saved when it's
started (like a coach messaging all of a child's parents and guardians), a team's chat, whose members are worked out
from its roster each time (members.py), or an organization and one person, which all of the organization's admins
share and answer in as the organization, started when it sends them a message from the Marketing page."""

from django.conf import settings
from django.db import models


class Conversation(models.Model):
    class Kind(models.TextChoices):
        DIRECT = 'direct', 'Two people'
        GROUP = 'group', 'Group'
        TEAM = 'team', 'Team chat'
        ORGANIZATION = 'organization', 'An organization and someone'

    kind = models.CharField(max_length=20, choices=Kind.choices)
    # For a team's chat.
    team = models.OneToOneField('teams.Team', on_delete=models.CASCADE, null=True, blank=True, related_name='chat')
    # For an organization and someone: the organization, whose admins answer for it, and who it's with.
    organization = models.ForeignKey(
        'organizations.Organization', on_delete=models.CASCADE, null=True, blank=True, related_name='conversations',
    )
    person = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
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
            models.UniqueConstraint(
                fields=['organization', 'person'], condition=models.Q(kind='organization'),
                name='one_conversation_per_organization_and_person',
            ),
        ]

    def __str__(self):
        if self.team_id:
            return f'Team chat of {self.team}'
        if self.organization_id:
            return f'{self.organization} and {self.person}'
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
    # Hidden from everyone while EveryGameHQ staff review it, once two people have reported it.
    hidden_at = models.DateTimeField(null=True, blank=True)
    # Sent from the Marketing page to many families at once, each in their own conversation with the coach
    # (outreach.CoachMessage), which says so, and lets them stop the coach's Marketing messages.
    coach_message = models.ForeignKey('outreach.CoachMessage', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    # When it last changed after it was sent: removed, hidden, or its poll voted on or closed. Open conversations ask for
    # what changed since they last looked.
    changed_at = models.DateTimeField(null=True, blank=True, db_index=True)

    class Meta:
        ordering = ['id']

    def __str__(self):
        return f'{self.sender}: {self.text[:40]}'


class Poll(models.Model):
    """A question in a team's chat, asked by whoever runs the team, with one answer for each player on it: an adult
    player answers for themselves, and a youth's parents and guardians for them. The message's text is the question."""

    message = models.OneToOneField(Message, on_delete=models.CASCADE, related_name='poll')
    # When it stops taking answers, if it does.
    closes_at = models.DateTimeField(null=True, blank=True)
    # When whoever runs the team closed it early.
    closed_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return self.message.text[:60]

    def closed(self, now):
        return bool(self.closed_at or (self.closes_at and self.closes_at <= now))


class PollOption(models.Model):
    poll = models.ForeignKey(Poll, on_delete=models.CASCADE, related_name='options')
    text = models.CharField(max_length=100)
    position = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ['position', 'id']

    def __str__(self):
        return self.text


class PollVote(models.Model):
    """A player's answer, and who gave it: the player, or one of their parents or guardians. Answering again changes it."""

    poll = models.ForeignKey(Poll, on_delete=models.CASCADE, related_name='votes')
    option = models.ForeignKey(PollOption, on_delete=models.CASCADE, related_name='votes')
    player = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    # Kept when their account is deleted, without them.
    voted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['poll', 'player'], name='one_vote_per_player')]

    def __str__(self):
        return f'{self.player}: {self.option}'


class Block(models.Model):
    """Someone who can't start conversations with this person, add them to groups, or message them one to one; or an
    organization that can't message them anymore."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='message_blocks')
    blocked = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    organization = models.ForeignKey('organizations.Organization', on_delete=models.CASCADE, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']
        constraints = [
            models.UniqueConstraint(fields=['user', 'blocked'], name='block_someone_once'),
            models.UniqueConstraint(fields=['user', 'organization'], name='message_block_an_organization_once'),
            models.CheckConstraint(
                condition=models.Q(blocked__isnull=True) ^ models.Q(organization__isnull=True), name='blocks_someone_or_an_organization',
            ),
        ]

    def __str__(self):
        return f'{self.user} blocks {self.blocked or self.organization}'


class Report(models.Model):
    """Someone in a conversation reporting a message to EveryGameHQ. They stop seeing it right away, everyone does
    once two people have reported it, and staff review it on the Reports page (moderation/)."""

    message = models.ForeignKey(Message, on_delete=models.CASCADE, related_name='reports')
    reported_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    # Why, from moderation.reasons.Reason. Blank on reports made before people chose one.
    category = models.CharField(max_length=20, blank=True)
    # More, in their own words.
    reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    # When EveryGameHQ staff dealt with it.
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at', '-id']
        # Once staff have dealt with it, they can report it again.
        constraints = [
            models.UniqueConstraint(
                fields=['message', 'reported_by'], condition=models.Q(resolved_at__isnull=True), name='report_a_message_once',
            ),
        ]

    def __str__(self):
        return f'{self.reported_by} reported {self.message}'


class PersonReport(models.Model):
    """Someone reporting the other person in a conversation between the two of them, like a stranger sending unwanted
    messages. Staff see that person's messages there with it, on the Reports page (moderation/)."""

    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name='person_reports')
    person = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    reported_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    # Why, from moderation.reasons.Reason, and more in their own words.
    category = models.CharField(max_length=20)
    reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    # When EveryGameHQ staff dealt with it.
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at', '-id']
        constraints = [
            models.UniqueConstraint(
                fields=['conversation', 'reported_by'], condition=models.Q(resolved_at__isnull=True), name='report_a_person_once',
            ),
        ]

    def __str__(self):
        return f'{self.reported_by} reported {self.person}'
