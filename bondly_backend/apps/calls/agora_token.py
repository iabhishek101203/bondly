"""
Agora RTC token generation.

Uses the official agora-token-builder package.

Install: pip install agora-token-builder
"""

import hashlib
import logging
import time
from django.conf import settings

logger = logging.getLogger(__name__)

# Token expires in 1 hour
TOKEN_EXPIRY_SECONDS = 3600


def build_rtc_token(channel_name: str, uid: int, role: str = 'publisher') -> str:
    """
    Generate an Agora RTC token.

    Args:
        channel_name : Agora channel name (unique per call session)
        uid          : Agora UID — use 0 to let Agora assign one,
                       or use a deterministic int derived from firebase_uid
        role         : 'publisher' (can send audio/video) or 'subscriber'

    Returns:
        Agora token string.

    Raises:
        ValueError if Agora credentials are not configured (and not in DEBUG).
    """
    app_id   = settings.AGORA_APP_ID
    app_cert = settings.AGORA_APP_CERTIFICATE

    if not app_id or not app_cert:
        raise ValueError(
            'AGORA_APP_ID and AGORA_APP_CERTIFICATE must be configured.'
        )

    try:
        from agora_token_builder.RtcTokenBuilder import (
            RtcTokenBuilder,
            Role_Publisher,
            Role_Subscriber,
        )
        agora_role = Role_Publisher if role == 'publisher' else Role_Subscriber
        expiry = int(time.time()) + TOKEN_EXPIRY_SECONDS
        token = RtcTokenBuilder.buildTokenWithUid(
            app_id, app_cert, channel_name, uid, agora_role, expiry
        )
        return token
    except ImportError:
        logger.error(
            'agora-token-builder not installed. '
            'Run: pip install agora-token-builder'
        )
        raise ValueError('Agora token builder is not installed.') 


def firebase_uid_to_agora_uid(firebase_uid: str) -> int:
    """
    Convert a Firebase UID string to a deterministic Agora 32-bit unsigned UID.
    Uses SHA-256 (unlike Python's hash(), which is salted per process) and
    ensures a non-zero value since Agora reserves 0 for auto-assignment.
    """
    digest = hashlib.sha256(firebase_uid.encode('utf-8')).digest()
    return (int.from_bytes(digest[:4], 'big') % (2 ** 32 - 1)) + 1
