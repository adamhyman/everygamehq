from django.contrib import admin

from .models import Block, Conversation, Member, Message, PersonReport, Poll, PollOption, PollVote, Report


@admin.register(Conversation)
class ConversationAdmin(admin.ModelAdmin):
    list_display = ['id', 'kind', 'team', 'name', 'player', 'started_by', 'last_message_at']
    list_filter = ['kind']
    raw_id_fields = ['team', 'player', 'started_by']


@admin.register(Member)
class MemberAdmin(admin.ModelAdmin):
    list_display = ['conversation', 'user', 'muted', 'joined_at', 'left_at']
    raw_id_fields = ['conversation', 'user']


@admin.register(Message)
class MessageAdmin(admin.ModelAdmin):
    list_display = ['created_at', 'conversation', 'sender', 'text', 'removed_at']
    raw_id_fields = ['conversation', 'sender', 'removed_by']


@admin.register(Block)
class BlockAdmin(admin.ModelAdmin):
    list_display = ['user', 'blocked', 'created_at']
    raw_id_fields = ['user', 'blocked']


@admin.register(Report)
class ReportAdmin(admin.ModelAdmin):
    list_display = ['created_at', 'reported_by', 'message_text', 'reason', 'resolved_at']
    list_filter = ['resolved_at']
    raw_id_fields = ['message', 'reported_by']

    @admin.display(description='Message')
    def message_text(self, report):
        return report.message.text[:100]


class PollOptionInline(admin.TabularInline):
    model = PollOption
    extra = 0


@admin.register(Poll)
class PollAdmin(admin.ModelAdmin):
    list_display = ['message', 'closes_at', 'closed_at']
    raw_id_fields = ['message']
    inlines = [PollOptionInline]


@admin.register(PollVote)
class PollVoteAdmin(admin.ModelAdmin):
    list_display = ['poll', 'player', 'option', 'voted_by', 'updated_at']
    raw_id_fields = ['poll', 'option', 'player', 'voted_by']


@admin.register(PersonReport)
class PersonReportAdmin(admin.ModelAdmin):
    list_display = ['created_at', 'reported_by', 'person', 'category', 'resolved_at']
    raw_id_fields = ['conversation', 'person', 'reported_by']
