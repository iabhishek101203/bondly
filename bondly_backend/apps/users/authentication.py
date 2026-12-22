"""
Firebase ID Token authentication for Django REST Framework.

Flow:
  Flutter  →  Firebase Auth  →  Firebase ID Token
  →  HTTP  Authorization: Bearer <token>
  →  Django  →  verify_id_token()  →  uid
  →  get_or_create  BondlyUser  →  attach to request.user

Never trust a UID sent directly by the client.
The uid is ALWAYS derived from the verified Firebase token.
"""

import logging
import threading
from django.conf import settings
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed

logger = logging.getLogger(__name__)

# ── Firebase Admin SDK initialisation (lazy, thread-safe) ─────────────
_firebase_init_lock = threading.Lock()
_firebase_app = None


def _get_firebase_app():
    """Initialise Firebase Admin SDK once and cache it."""
    global _firebase_app
    if _firebase_app is not None:
        return _firebase_app

    with _firebase_init_lock:
        if _firebase_app is not None:
            return _firebase_app

        try:
            import firebase_admin
            from firebase_admin import credentials

            # Check if already initialised (e.g. during tests)
            try:
                _firebase_app = firebase_admin.get_app()
                return _firebase_app
            except ValueError:
                pass  # Not initialised yet

            # Option A: credentials JSON file path
            creds_path = settings.FIREBASE_CREDENTIALS_PATH
            if creds_path and __import__('os').path.exists(creds_path):
                cred = credentials.Certificate(creds_path)
                logger.info('Firebase: initialised from credentials file.')
            else:
                # Option B: individual environment variables
                private_key = settings.FIREBASE_PRIVATE_KEY
                client_email = settings.FIREBASE_CLIENT_EMAIL
                project_id = settings.FIREBASE_PROJECT_ID

                if not all([private_key, client_email, project_id]):
                    raise ValueError(
                        'Firebase credentials not configured. '
                        'Set FIREBASE_CREDENTIALS_PATH or individual FIREBASE_* env vars.'
                    )

                cred = credentials.Certificate({
                    'type': 'service_account',
                    'project_id': project_id,
                    'private_key_id': settings.FIREBASE_PRIVATE_KEY_ID,
                    'private_key': private_key,
                    'client_email': client_email,
                    'client_id': settings.FIREBASE_CLIENT_ID,
                    'auth_uri': 'https://accounts.google.com/o/oauth2/auth',
                    'token_uri': 'https://oauth2.googleapis.com/token',
                    'auth_provider_x509_cert_url': 'https://www.googleapis.com/oauth2/v1/certs',
                    'client_x509_cert_url': settings.FIREBASE_CLIENT_CERT_URL,
                })
                logger.info('Firebase: initialised from environment variables.')

            _firebase_app = firebase_admin.initialize_app(cred)
            return _firebase_app

        except Exception as exc:
            logger.error('Firebase initialisation failed: %s', exc)
            raise


def verify_firebase_token(id_token: str) -> dict:
    """
    Verify a Firebase ID token and return the decoded token payload.
    Raises AuthenticationFailed on any error.
    """
    try:
        _get_firebase_app()
        from firebase_admin import auth as firebase_auth
        decoded = firebase_auth.verify_id_token(id_token)
        return decoded
    except Exception as exc:
        logger.warning('Firebase token verification failed: %s', exc)
        raise AuthenticationFailed(f'Invalid or expired Firebase token: {exc}')


class FirebaseAuthentication(BaseAuthentication):
    """
    DRF authentication class.
    Reads:  Authorization: Bearer <FIREBASE_ID_TOKEN>
    Sets:   request.user  →  BondlyUser instance
            request.auth  →  decoded Firebase token dict
    """

    def authenticate(self, request):
        auth_header = request.META.get('HTTP_AUTHORIZATION', '')
        if not auth_header.startswith('Bearer '):
            return None  # Not a Firebase token request — let other authenticators try

        id_token = auth_header[len('Bearer '):]
        if not id_token:
            raise AuthenticationFailed('Empty Bearer token.')

        decoded_token = verify_firebase_token(id_token)
        uid = decoded_token.get('uid')
        if not uid:
            raise AuthenticationFailed('Firebase token missing uid.')

        # Get or create the Django user record
        user = self._get_or_create_user(uid, decoded_token)
        return (user, decoded_token)

    def _get_or_create_user(self, uid: str, decoded_token: dict):
        """
        Find the BondlyUser by firebase_uid, or create a new one.
        Also syncs identity fields from Firebase if available.
        """
        from apps.users.models import BondlyUser
        email = decoded_token.get('email', '')
        name = decoded_token.get('name', '') or email.split('@')[0]
        phone = decoded_token.get('phone_number', '')

        user, created = BondlyUser.objects.get_or_create(
            firebase_uid=uid,
            defaults={
                'email': email,
                'name': name,
                'phone': phone,
            }
        )

        if not created:
            # Keep verified identity fields in sync with Firebase Auth.
            changed = False
            if email and user.email != email:
                user.email = email
                changed = True
            if name and not user.name:
                user.name = name
                changed = True
            if phone and not user.phone:
                user.phone = phone
                changed = True
            if changed:
                user.save(update_fields=['email', 'name', 'phone', 'updated_at'])

        return user

    def authenticate_header(self, request):
        return 'Bearer realm="Bondly API"'
