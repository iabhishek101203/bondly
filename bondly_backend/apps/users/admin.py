from django.contrib import admin
from .models import BondlyUser, DailyRewardLog


@admin.register(BondlyUser)
class BondlyUserAdmin(admin.ModelAdmin):
    list_display = ['firebase_uid', 'name', 'email', 'role', 'kyc_status', 'created_at']
    list_filter = ['role', 'kyc_status', 'is_active']
    search_fields = ['firebase_uid', 'name', 'email', 'phone']
    readonly_fields = ['firebase_uid', 'created_at', 'updated_at']
    ordering = ['-created_at']


@admin.register(DailyRewardLog)
class DailyRewardLogAdmin(admin.ModelAdmin):
    list_display = ['user', 'reward_date', 'tokens_awarded', 'streak_day', 'claimed_at']
    list_filter = ['reward_date']
    search_fields = ['user__firebase_uid', 'user__name', 'user__email']
    readonly_fields = ['user', 'reward_date', 'tokens_awarded', 'streak_day', 'claimed_at']
    ordering = ['-claimed_at']
