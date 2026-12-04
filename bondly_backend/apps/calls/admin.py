from django.contrib import admin
from .models import CallSession


@admin.register(CallSession)
class CallSessionAdmin(admin.ModelAdmin):
    list_display  = ['id', 'channel_name', 'caller', 'callee', 'call_type',
                     'status', 'duration_seconds', 'tokens_deducted', 'started_at']
    list_filter   = ['status', 'call_type']
    search_fields = ['channel_name', 'caller__firebase_uid', 'callee__firebase_uid',
                     'caller__name', 'callee__name']
    readonly_fields = ['started_at', 'channel_name']
    ordering = ['-started_at']
