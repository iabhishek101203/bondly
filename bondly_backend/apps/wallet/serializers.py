from rest_framework import serializers


class GiftRequestSerializer(serializers.Serializer):
    speaker_uid = serializers.CharField(max_length=128)
    room_id = serializers.CharField(max_length=128)
    gift_id = serializers.CharField(max_length=32)
    idempotency_key = serializers.CharField(max_length=160)
