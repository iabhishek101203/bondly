"""
Serializers for the users app.
"""

from rest_framework import serializers
from .models import BondlyUser, DailyRewardLog


class BondlyUserSerializer(serializers.ModelSerializer):
    class Meta:
        model = BondlyUser
        fields = [
            'firebase_uid', 'email', 'name', 'phone',
            'role', 'kyc_status', 'is_kyc_approved',
            'created_at', 'updated_at',
        ]
        read_only_fields = [
            'firebase_uid', 'kyc_status', 'is_kyc_approved',
            'created_at', 'updated_at',
        ]


class UserUpdateSerializer(serializers.ModelSerializer):
    """Used for PUT /api/users/me/.

    Security policy: `role` is deliberately NOT a client-writable field.
    Clients may initialize the non-privileged 'listener' role exactly once
    (handled explicitly in apps.users.views.me); privileged 'speaker'
    access is granted only by trusted staff through Django admin.
    """

    class Meta:
        model = BondlyUser
        fields = ['name', 'phone']


class DailyRewardLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = DailyRewardLog
        fields = ['reward_date', 'tokens_awarded', 'streak_day', 'claimed_at']
