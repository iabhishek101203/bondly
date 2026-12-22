"""
Rooms API views.

Endpoints
─────────
GET  /api/rooms/                  → list live rooms (audit records)
POST /api/rooms/                  → speaker creates a room (audit record)
GET  /api/rooms/<id>/             → room detail
POST /api/rooms/<id>/end/         → speaker ends room (updates audit record)
POST /api/rooms/<id>/sync/        → sync participant/gift counts from Firestore
"""

import logging
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import Room
from .serializers import RoomSerializer, RoomCreateSerializer
from apps.users.models import BondlyUser

logger = logging.getLogger(__name__)


def _success(data=None, message='', status_code=status.HTTP_200_OK):
    return Response({'success': True, 'data': data, 'message': message}, status=status_code)


def _error(message, errors=None, status_code=status.HTTP_400_BAD_REQUEST):
    return Response({'success': False, 'message': message, 'errors': errors or {}}, status=status_code)


@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
def room_list_create(request):
    if request.method == 'GET':
        # Return live rooms ordered by start time
        rooms = Room.objects.filter(is_live=True).select_related('host').order_by('-started_at')
        return _success(data=RoomSerializer(rooms, many=True).data)

    # POST — speaker creates a room
    user: BondlyUser = request.user
    if not user.is_speaker:
        return _error('Only speakers can create rooms.', status_code=status.HTTP_403_FORBIDDEN)

    serializer = RoomCreateSerializer(data=request.data)
    if not serializer.is_valid():
        return _error('Invalid data.', errors=serializer.errors)

    room = Room.objects.create(
        host=user,
        title=serializer.validated_data['title'],
        category=serializer.validated_data.get('category', 'chat'),
        firestore_id=serializer.validated_data.get('firestore_id', ''),
        is_live=True,
    )
    logger.info('Room created: id=%d host=%s', room.id, user.firebase_uid)
    return _success(
        data=RoomSerializer(room).data,
        message='Room created.',
        status_code=status.HTTP_201_CREATED,
    )


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def room_detail(request, pk: int):
    try:
        room = Room.objects.select_related('host').get(pk=pk)
    except Room.DoesNotExist:
        return _error('Room not found.', status_code=status.HTTP_404_NOT_FOUND)
    return _success(data=RoomSerializer(room).data)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def room_end(request, pk: int):
    """Speaker ends their room session."""
    try:
        room = Room.objects.get(pk=pk)
    except Room.DoesNotExist:
        return _error('Room not found.', status_code=status.HTTP_404_NOT_FOUND)

    user: BondlyUser = request.user
    if room.host_id != user.id:
        return _error('Only the host can end this room.', status_code=status.HTTP_403_FORBIDDEN)

    if not room.is_live:
        return _success(data=RoomSerializer(room).data, message='Room already ended.')

    room.is_live   = False
    room.ended_at  = timezone.now()
    # Only participant count is mirrored. Gift and earnings totals come from
    # authenticated wallet operations, never from Flutter.
    peak = request.data.get('peak_participants')
    if peak is not None:
        try:
            peak = int(peak)
            if peak < 0:
                raise ValueError
            room.peak_participants = max(room.peak_participants, peak)
        except (TypeError, ValueError):
            return _error('peak_participants must be a non-negative integer.')
    room.save()

    logger.info('Room ended: id=%d host=%s duration=%s min',
                room.id, user.firebase_uid, room.duration_minutes)
    return _success(data=RoomSerializer(room).data, message='Room ended.')


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def room_sync(request, pk: int):
    """Sync counts from Firestore (called by Flutter after participant/gift changes)."""
    try:
        room = Room.objects.get(pk=pk)
    except Room.DoesNotExist:
        return _error('Room not found.', status_code=status.HTTP_404_NOT_FOUND)

    user: BondlyUser = request.user
    if room.host_id != user.id:
        return _error('Only the host can sync this room.', status_code=status.HTTP_403_FORBIDDEN)

    peak = request.data.get('peak_participants')
    update_fields = []
    if peak is not None:
        try:
            peak = int(peak)
            if peak < 0:
                raise ValueError
            room.peak_participants = max(room.peak_participants, peak)
            update_fields.append('peak_participants')
        except (TypeError, ValueError):
            return _error('peak_participants must be a non-negative integer.')

    if update_fields:
        room.save(update_fields=update_fields)

    return _success(data=RoomSerializer(room).data, message='Room synced.')
