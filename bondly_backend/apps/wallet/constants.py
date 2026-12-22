"""Single source of truth for Bondly token valuation and revenue-split constants."""

from decimal import Decimal

CURRENCY_PER_TOKEN = Decimal('0.50')
MINIMUM_WITHDRAWAL_TOKENS = 1000
SPEAKER_REVENUE_SHARE_PERCENT = 70


def tokens_to_inr(tokens: int) -> Decimal:
    """Convert a whole token count into exact INR using Decimal arithmetic."""
    return (Decimal(tokens) * CURRENCY_PER_TOKEN).quantize(Decimal('0.01'))


def split_speaker_and_platform(tokens: int) -> tuple[int, int]:
    """Return (speaker_tokens, platform_commission_tokens) for a gross token charge."""
    speaker_tokens = (tokens * SPEAKER_REVENUE_SHARE_PERCENT) // 100
    platform_tokens = tokens - speaker_tokens
    return speaker_tokens, platform_tokens
