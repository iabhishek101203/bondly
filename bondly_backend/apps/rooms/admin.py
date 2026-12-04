from django.contrib import admin
from .models import Room


@admin.register(Room)
class RoomAdmin(admin.ModelAdmin):
    list_display  = ['id', 'title', 'host', 'category', 'is_live',
                     'peak_participants', 'total_gifts_tokens', 'started_at', 'ended_at']
    list_filter   = ['is_live', 'category']
    search_fields = ['title', 'host__name', 'host__firebase_uid', 'firestore_id']
    readonly_fields = ['started_at']
    ordering      = ['-started_at']
