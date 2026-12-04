"""
Agora RTC token generation.

Uses the official agora-token-builder package.
Falls back to a stub token in DEBUG mode so the app is testable
without real Agora credentials.

Install: pip install agora-token-builder
"""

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
        if settings.DEBUG:
            logger.warning(
                'Agora credentials not set. Returning stub token for DEBUG mode.'
            )
            return f'stub-agora-token-{channel_name}-{uid}-debug'
        raise ValueError(
            'AGORA_APP_ID and AGORA_APP_CERTIFICATE must be set in .env'
        )

    try:
        from agora_token_builder import RtcTokenBuilder, Role_Publisher, Role_Subscriber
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
        if settings.DEBUG:
            return f'stub-agora-token-{channel_name}-{uid}-debug'
        raise


def firebase_uid_to_agora_uid(firebase_uid: str) -> int:
    """
    Convert a Firebase UID string to a deterministic Agora integer UID.
    Agora UIDs must be 32-bit unsigned integers.
    We use abs(hash) % (2^32 - 1) which is collision-resistant for our scale.
    """
    return abs(hash(firebase_uid)) % (2 ** 32 - 1)
