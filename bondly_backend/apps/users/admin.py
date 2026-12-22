import logging

from django.contrib import admin

from .models import BondlyUser, DailyRewardLog

logger = logging.getLogger(__name__)


@admin.register(BondlyUser)
class BondlyUserAdmin(admin.ModelAdmin):
    list_display = [
        'firebase_uid', 'name', 'email', 'role',
        'speaker_application_status', 'kyc_status', 'role_initialized', 'created_at',
    ]
    list_filter = ['role', 'speaker_application_status', 'kyc_status', 'role_initialized', 'is_active']
    search_fields = ['firebase_uid', 'name', 'email', 'phone']
    readonly_fields = ['firebase_uid', 'created_at', 'updated_at']
    ordering = ['-created_at']

    actions = ['grant_speaker_access', 'revoke_speaker_access']

    @admin.action(description='🎙️ Grant speaker access (trusted staff approval)')
    def grant_speaker_access(self, request, queryset):
        granted = 0
        for user in queryset:
            user.role = BondlyUser.Role.SPEAKER
            user.role_initialized = True
            user.speaker_application_status = BondlyUser.SpeakerApplicationStatus.APPROVED
            user.save(update_fields=[
                'role', 'role_initialized', 'speaker_application_status', 'updated_at',
            ])
            granted += 1
            logger.info(
                'Speaker role granted by staff: user=%s staff=%s',
                user.firebase_uid, getattr(request.user, 'username', 'unknown'),
            )
        self.message_user(request, f'{granted} user(s) granted speaker access.')

    @admin.action(description='↩️ Revoke speaker access')
    def revoke_speaker_access(self, request, queryset):
        revoked = 0
        for user in queryset.filter(role=BondlyUser.Role.SPEAKER):
            user.role = BondlyUser.Role.LISTENER
            user.speaker_application_status = BondlyUser.SpeakerApplicationStatus.REJECTED
            user.save(update_fields=[
                'role', 'speaker_application_status', 'updated_at',
            ])
            revoked += 1
            logger.info(
                'Speaker role revoked by staff: user=%s staff=%s',
                user.firebase_uid, getattr(request.user, 'username', 'unknown'),
            )
        self.message_user(request, f'{revoked} user(s) reverted to listener.')


@admin.register(DailyRewardLog)
class DailyRewardLogAdmin(admin.ModelAdmin):
    list_display = ['user', 'reward_date', 'tokens_awarded', 'streak_day', 'claimed_at']
    list_filter = ['reward_date']
    search_fields = ['user__firebase_uid', 'user__name', 'user__email']
    readonly_fields = ['user', 'reward_date', 'tokens_awarded', 'streak_day', 'claimed_at']
    ordering = ['-claimed_at']
