from rest_framework import serializers
from .models import Room


class RoomSerializer(serializers.ModelSerializer):
    host_name = serializers.CharField(source='host.name', read_only=True)
    host_uid  = serializers.CharField(source='host.firebase_uid', read_only=True)
    duration_minutes = serializers.IntegerField(read_only=True)

    class Meta:
        model  = Room
        fields = [
            'id', 'firestore_id', 'host_uid', 'host_name',
            'title', 'category', 'is_live',
            'peak_participants', 'total_gifts_tokens', 'speaker_earned_tokens',
            'duration_minutes', 'started_at', 'ended_at',
        ]
        read_only_fields = [
            'id', 'host_uid', 'host_name', 'is_live',
            'peak_participants', 'total_gifts_tokens', 'speaker_earned_tokens',
            'duration_minutes', 'started_at', 'ended_at',
        ]


class RoomCreateSerializer(serializers.Serializer):
    title        = serializers.CharField(max_length=200)
    category     = serializers.ChoiceField(choices=Room.Category.choices, default='chat')
    firestore_id = serializers.CharField(max_length=128, required=False, allow_blank=True)
