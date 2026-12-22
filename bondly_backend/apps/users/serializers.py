"""
Serializers for the users app.
"""

import re

from rest_framework import serializers
from .models import BondlyUser, DailyRewardLog


class BondlyUserSerializer(serializers.ModelSerializer):
    class Meta:
        model = BondlyUser
        fields = [
            'firebase_uid', 'email', 'name', 'phone',
            'role', 'role_initialized', 'speaker_application_status',
            'kyc_status', 'is_kyc_approved',
            'created_at', 'updated_at',
        ]
        read_only_fields = [
            'firebase_uid', 'role', 'role_initialized',
            'speaker_application_status', 'kyc_status', 'is_kyc_approved',
            'created_at', 'updated_at',
        ]


class PublicBondlyUserSerializer(serializers.ModelSerializer):
    """Minimal public profile returned by GET /api/users/<uid>/."""

    class Meta:
        model = BondlyUser
        fields = ['firebase_uid', 'name', 'role', 'created_at']
        read_only_fields = fields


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

    def validate_name(self, value):
        value = str(value).strip()
        if not value:
            raise serializers.ValidationError('Name cannot be blank.')
        return value

    def validate_phone(self, value):
        value = str(value).strip()
        if not value:
            return ''
        if len(value) > 20:
            raise serializers.ValidationError('Phone number is too long.')
        if not re.fullmatch(r'\+?[0-9][0-9\s().-]*', value):
            raise serializers.ValidationError('Invalid phone number.')
        digits = re.sub(r'\D', '', value)
        if len(digits) < 7 or len(digits) > 15:
            raise serializers.ValidationError('Invalid phone number.')
        return value


class DailyRewardLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = DailyRewardLog
        fields = ['reward_date', 'tokens_awarded', 'streak_day', 'claimed_at']
