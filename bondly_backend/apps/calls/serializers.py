from rest_framework import serializers
from .models import CallSession


class CallSessionSerializer(serializers.ModelSerializer):
    caller_uid   = serializers.CharField(source='caller.firebase_uid',  read_only=True)
    caller_name  = serializers.CharField(source='caller.name',          read_only=True)
    callee_uid   = serializers.CharField(source='callee.firebase_uid',  read_only=True)
    callee_name  = serializers.CharField(source='callee.name',          read_only=True)

    class Meta:
        model  = CallSession
        fields = [
            'id', 'channel_name',
            'caller_uid', 'caller_name',
            'callee_uid', 'callee_name',
            'call_type', 'status',
            'started_at', 'ended_at', 'duration_seconds',
            'tokens_deducted', 'tokens_earned',
        ]
        read_only_fields = fields
