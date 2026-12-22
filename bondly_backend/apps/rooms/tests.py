"""Tests for rooms app."""

import json
from django.test import TestCase
from rest_framework.test import APIClient
from apps.users.models import BondlyUser
from apps.rooms.models import Room


def make_user(uid='uid_r001', role='speaker'):
    return BondlyUser.objects.create(
        firebase_uid=uid, name='Room Host', email=f'{uid}@test.com', role=role,
    )


def auth_client(user):
    c = APIClient()
    c.force_authenticate(user=user)
    return c


class RoomListTest(TestCase):

    def setUp(self):
        self.speaker = make_user()
        self.listener = make_user(uid='uid_r002', role='listener')
        self.client = auth_client(self.listener)

    def test_list_rooms_returns_200(self):
        Room.objects.create(host=self.speaker, title='Test Room', category='chat', is_live=True)
        response = self.client.get('/api/rooms/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()['data']), 1)

    def test_empty_list_returns_200(self):
        response = self.client.get('/api/rooms/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['data'], [])


class RoomCreateTest(TestCase):

    def setUp(self):
        self.speaker = make_user()
        self.listener = make_user(uid='uid_r003', role='listener')

    def test_speaker_can_create_room(self):
        client = auth_client(self.speaker)
        response = client.post(
            '/api/rooms/',
            data=json.dumps({'title': 'My Live Room', 'category': 'singing'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 201)
        self.assertTrue(Room.objects.filter(host=self.speaker).exists())

    def test_listener_cannot_create_room(self):
        client = auth_client(self.listener)
        response = client.post(
            '/api/rooms/',
            data=json.dumps({'title': 'Listener Room', 'category': 'chat'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 403)


class RoomFirestoreIdUniquenessTest(TestCase):
    """Schema contract: blank firestore_id values may repeat; real IDs may not."""

    def setUp(self):
        self.speaker = make_user()
        self.client = auth_client(self.speaker)

    def test_multiple_rooms_without_firestore_id_are_allowed(self):
        Room.objects.create(host=self.speaker, title='Room A', category='chat')
        Room.objects.create(host=self.speaker, title='Room B', category='chat')
        self.assertEqual(Room.objects.count(), 2)

    def test_duplicate_nonempty_firestore_id_is_rejected(self):
        from django.db import IntegrityError
        Room.objects.create(
            host=self.speaker, title='Room A', category='chat',
            firestore_id='room-fs-1',
        )
        with self.assertRaises(IntegrityError):
            Room.objects.create(
                host=self.speaker, title='Room B', category='chat',
                firestore_id='room-fs-1',
            )


class RoomEndTest(TestCase):

    def setUp(self):
        self.speaker = make_user()
        self.room = Room.objects.create(
            host=self.speaker, title='Live Room', category='fun', is_live=True,
        )
        self.client = auth_client(self.speaker)

    def test_host_can_end_room(self):
        response = self.client.post(
            f'/api/rooms/{self.room.id}/end/',
            data=json.dumps({'peak_participants': 15, 'total_gifts_tokens': 500}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.room.refresh_from_db()
        self.assertFalse(self.room.is_live)
        self.assertEqual(self.room.peak_participants, 15)

    def test_non_host_cannot_end_room(self):
        other = make_user(uid='uid_r_other')
        client = auth_client(other)
        response = client.post(f'/api/rooms/{self.room.id}/end/')
        self.assertEqual(response.status_code, 403)

    def test_host_sync_rejects_negative_participants(self):
        response = self.client.post(
            f'/api/rooms/{self.room.id}/sync/',
            data=json.dumps({'peak_participants': -1}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)

    def test_non_host_cannot_sync_room(self):
        other = make_user(uid='uid_r_sync_other')
        response = auth_client(other).post(
            f'/api/rooms/{self.room.id}/sync/',
            data=json.dumps({'peak_participants': 20}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 403)

    def test_financial_room_fields_cannot_be_set_by_client(self):
        response = self.client.post(
            f'/api/rooms/{self.room.id}/end/',
            data=json.dumps({
                'total_gifts_tokens': 9999,
                'speaker_earned_tokens': 9999,
            }),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200)
        self.room.refresh_from_db()
        self.assertEqual(self.room.total_gifts_tokens, 0)
        self.assertEqual(self.room.speaker_earned_tokens, 0)
