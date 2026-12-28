from datetime import timedelta
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.users.models import BondlyUser, DailyRewardLog
from .catalog import GIFT_CATALOG
from .constants import split_speaker_and_platform, tokens_to_inr
from .models import (
    Wallet, WalletOperation, WalletReconciliation, WalletTransaction,
)


class WalletError(Exception):
    pass


DAILY_REWARD_BASE_TOKENS = 10
DAILY_REWARD_BONUS_TOKENS = 25
DAILY_REWARD_BONUS_EVERY_STREAK_DAYS = 3


def daily_reward_tokens(streak):
    """Single source of the daily reward rule (10 base, +25 every 3rd day)."""
    bonus = (
        DAILY_REWARD_BONUS_TOKENS
        if streak % DAILY_REWARD_BONUS_EVERY_STREAK_DAYS == 0
        else 0
    )
    return DAILY_REWARD_BASE_TOKENS + bonus


class WalletNotActive(WalletError):
    pass


class InsufficientBalance(WalletError):
    pass


class InvalidGift(WalletError):
    pass


class DuplicateIdempotencyKey(WalletError):
    pass


def _ensure_wallet(user):
    wallet, _ = Wallet.objects.get_or_create(user=user)
    return wallet


def _lock_wallets(*users):
    wallets = [_ensure_wallet(user) for user in users]
    return {
        wallet.user_id: wallet
        for wallet in Wallet.objects.select_for_update()
        .filter(pk__in=[wallet.pk for wallet in wallets])
        .order_by('pk')
    }


def _require_active(wallet):
    if wallet.status != Wallet.Status.ACTIVE:
        raise WalletNotActive(
            'Wallet is locked until its opening balance has been reviewed.'
        )


def _create_operation(user, kind, idempotency_key, *, counterparty=None,
                      reference_id='', metadata=None):
    try:
        with transaction.atomic():
            return WalletOperation.objects.create(
                user=user,
                counterparty=counterparty,
                kind=kind,
                idempotency_key=idempotency_key,
                reference_id=reference_id,
                metadata=metadata or {},
            )
    except IntegrityError as exc:
        raise DuplicateIdempotencyKey('This operation was already recorded.') from exc


def _record_entry(operation, wallet, *, token_delta=0, earning_delta=0,
                  withdrawn_delta=0):
    wallet.token_balance += token_delta
    wallet.earning_balance += earning_delta
    wallet.total_withdrawn_tokens += withdrawn_delta
    if min(wallet.token_balance, wallet.earning_balance, wallet.total_withdrawn_tokens) < 0:
        raise InsufficientBalance('Insufficient wallet balance.')
    wallet.save(update_fields=[
        'token_balance', 'earning_balance', 'total_withdrawn_tokens', 'updated_at',
    ])
    return WalletTransaction.objects.create(
        operation=operation,
        wallet=wallet,
        token_delta=token_delta,
        earning_delta=earning_delta,
        withdrawn_delta=withdrawn_delta,
        token_balance_after=wallet.token_balance,
        earning_balance_after=wallet.earning_balance,
        total_withdrawn_after=wallet.total_withdrawn_tokens,
    )


class WalletService:
    @staticmethod
    def get_wallet(user):
        return _ensure_wallet(user)

    @staticmethod
    def reconcile_opening_balance(*, user, tokens, earnings, source_reference, reviewer):
        with transaction.atomic():
            wallet = _lock_wallets(user)[user.pk]
            existing = WalletReconciliation.objects.filter(wallet=wallet).first()
            if existing:
                if (existing.opening_tokens, existing.opening_earnings) != (tokens, earnings):
                    raise WalletError('A different opening balance was already reconciled.')
                return existing
            _require_pending_wallet(wallet)
            prior_transactions = wallet.transactions.all()
            token_balance = tokens + sum(item.token_delta for item in prior_transactions)
            earning_balance = earnings + sum(item.earning_delta for item in prior_transactions)
            if token_balance < 0 or earning_balance < 0:
                raise WalletError('Opening balance cannot offset a negative ledger balance.')
            operation = _create_operation(
                user, WalletOperation.Kind.OPENING_BALANCE,
                f'opening-balance:{wallet.pk}',
                reference_id=source_reference,
            )
            wallet.status = Wallet.Status.ACTIVE
            wallet.token_balance = token_balance
            wallet.earning_balance = earning_balance
            wallet.save(update_fields=[
                'status', 'token_balance', 'earning_balance', 'updated_at',
            ])
            WalletTransaction.objects.create(
                operation=operation,
                wallet=wallet,
                token_delta=tokens,
                earning_delta=earnings,
                token_balance_after=token_balance,
                earning_balance_after=earning_balance,
                total_withdrawn_after=wallet.total_withdrawn_tokens,
            )
            return WalletReconciliation.objects.create(
                wallet=wallet,
                opening_tokens=tokens,
                opening_earnings=earnings,
                source_reference=source_reference,
                reviewed_by=reviewer,
            )

    @staticmethod
    def activate_signup_bonus(*, user, tokens):
        if tokens <= 0:
            return WalletService.get_wallet(user)
        with transaction.atomic():
            wallet = _lock_wallets(user)[user.pk]
            if wallet.status == Wallet.Status.ACTIVE:
                return wallet
            _require_pending_wallet(wallet)
            if wallet.transactions.exists():
                return wallet
            wallet.status = Wallet.Status.ACTIVE
            wallet.token_balance = tokens
            wallet.save(update_fields=['status', 'token_balance', 'updated_at'])
            operation = _create_operation(
                user, WalletOperation.Kind.SIGNUP_BONUS,
                f'signup-bonus:{user.pk}',
            )
            WalletTransaction.objects.create(
                operation=operation,
                wallet=wallet,
                token_delta=tokens,
                token_balance_after=tokens,
                earning_balance_after=wallet.earning_balance,
                total_withdrawn_after=wallet.total_withdrawn_tokens,
            )
            return wallet

    @staticmethod
    def credit_payment(*, payment):
        with transaction.atomic():
            wallet = _lock_wallets(payment.user)[payment.user_id]
            key = f'payment:{payment.pk}'
            existing = WalletOperation.objects.filter(idempotency_key=key).first()
            if existing:
                return existing
            operation = _create_operation(
                payment.user, WalletOperation.Kind.PAYMENT, key,
                reference_id=payment.razorpay_payment_id,
                metadata={
                    'package_id': payment.package_id,
                    'amount_paise': payment.amount_paise,
                    'tokens': payment.total_tokens,
                },
            )
            _record_entry(operation, wallet, token_delta=payment.total_tokens)
            return operation

    @staticmethod
    def send_gift(*, sender, speaker, gift_id, idempotency_key, room_id):
        gift = GIFT_CATALOG.get(gift_id)
        if gift is None:
            raise InvalidGift('Unknown gift.')
        if sender.pk == speaker.pk:
            raise InvalidGift('You cannot send a gift to yourself.')
        if not idempotency_key or len(idempotency_key) > 160:
            raise InvalidGift('A valid idempotency key is required.')

        key = f'gift:{sender.pk}:{idempotency_key}'
        with transaction.atomic():
            existing = WalletOperation.objects.filter(idempotency_key=key).first()
            if existing:
                if (
                    existing.counterparty_id != speaker.pk
                    or existing.metadata.get('gift_id') != gift_id
                    or existing.metadata.get('room_id') != room_id
                ):
                    raise DuplicateIdempotencyKey('Idempotency key belongs to a different gift.')
                return existing
            wallets = _lock_wallets(sender, speaker)
            existing = WalletOperation.objects.filter(idempotency_key=key).first()
            if existing:
                if (
                    existing.counterparty_id != speaker.pk
                    or existing.metadata.get('gift_id') != gift_id
                    or existing.metadata.get('room_id') != room_id
                ):
                    raise DuplicateIdempotencyKey('Idempotency key belongs to a different gift.')
                return existing
            sender_wallet = wallets[sender.pk]
            speaker_wallet = wallets[speaker.pk]
            _require_active(sender_wallet)
            _require_active(speaker_wallet)
            if sender_wallet.token_balance < gift['tokens']:
                raise InsufficientBalance('Insufficient token balance.')
            speaker_share, platform_commission = split_speaker_and_platform(gift['tokens'])
            operation = _create_operation(
                sender, WalletOperation.Kind.GIFT, key,
                counterparty=speaker,
                reference_id=room_id,
                metadata={
                    'gift_id': gift_id,
                    'gift_name': gift['name'],
                    'gift_emoji': gift['emoji'],
                    'tokens': gift['tokens'],
                    'speaker_share': speaker_share,
                    'platform_commission': platform_commission,
                    'room_id': room_id,
                },
            )
            _record_entry(operation, sender_wallet, token_delta=-gift['tokens'])
            _record_entry(operation, speaker_wallet, earning_delta=speaker_share)
            return operation

    @staticmethod
    def charge_call(*, session, gross_tokens, allow_partial=True):
        """Atomically debit caller and credit callee for a completed call session.

        Idempotent on `call:<session.pk>`. When `allow_partial=True` (used by
        call termination), settles up to the caller's available token_balance so
        balances never go negative and completed sessions never remain unclosed.
        """
        if gross_tokens <= 0 or session.caller is None or session.callee is None:
            return None, 0, 0
        if session.caller_id == session.callee_id:
            return None, 0, 0

        key = f'call:{session.pk}'
        with transaction.atomic():
            existing = WalletOperation.objects.filter(idempotency_key=key).first()
            if existing:
                return (
                    existing,
                    int(existing.metadata.get('tokens_deducted', 0)),
                    int(existing.metadata.get('speaker_share', 0)),
                )
            wallets = _lock_wallets(session.caller, session.callee)
            existing = WalletOperation.objects.filter(idempotency_key=key).first()
            if existing:
                return (
                    existing,
                    int(existing.metadata.get('tokens_deducted', 0)),
                    int(existing.metadata.get('speaker_share', 0)),
                )
            caller_wallet = wallets[session.caller_id]
            callee_wallet = wallets[session.callee_id]
            _require_active(caller_wallet)
            _require_active(callee_wallet)

            if caller_wallet.token_balance < gross_tokens and not allow_partial:
                raise InsufficientBalance('Insufficient token balance for call.')

            charged = min(caller_wallet.token_balance, gross_tokens)
            if charged <= 0:
                return None, 0, 0

            speaker_share, platform_commission = split_speaker_and_platform(charged)
            operation = _create_operation(
                session.caller,
                WalletOperation.Kind.CALL_CHARGE,
                key,
                counterparty=session.callee,
                reference_id=str(session.pk),
                metadata={
                    'session_id': session.pk,
                    'channel_name': session.channel_name,
                    'call_type': session.call_type,
                    'duration_seconds': session.duration_seconds,
                    'gross_tokens': gross_tokens,
                    'tokens_deducted': charged,
                    'speaker_share': speaker_share,
                    'platform_commission': platform_commission,
                },
            )
            _record_entry(operation, caller_wallet, token_delta=-charged)
            _record_entry(operation, callee_wallet, earning_delta=speaker_share)
            return operation, charged, speaker_share

    @staticmethod
    def claim_daily_reward(*, user):
        today = timezone.localdate()
        with transaction.atomic():
            BondlyUser.objects.select_for_update().get(pk=user.pk)
            wallet = _lock_wallets(user)[user.pk]
            _require_active(wallet)
            existing = DailyRewardLog.objects.filter(user=user, reward_date=today).first()
            if existing:
                operation = WalletOperation.objects.filter(
                    idempotency_key=f'daily-reward:{user.pk}:{today.isoformat()}'
                ).first()
                return existing, operation, True
            previous = DailyRewardLog.objects.filter(user=user).order_by('-reward_date').first()
            streak = previous.streak_day + 1 if (
                previous and previous.reward_date == today - timedelta(days=1)
            ) else 1
            tokens = daily_reward_tokens(streak)
            log = DailyRewardLog.objects.create(
                user=user, reward_date=today, tokens_awarded=tokens, streak_day=streak
            )
            operation = _create_operation(
                user, WalletOperation.Kind.DAILY_REWARD,
                f'daily-reward:{user.pk}:{today.isoformat()}',
                metadata={'reward_date': today.isoformat(), 'streak': streak},
            )
            _record_entry(operation, wallet, token_delta=tokens)
            return log, operation, False

    @staticmethod
    def reserve_withdrawal(*, user, token_amount, idempotency_key, bank_details):
        key = f'withdrawal:{user.pk}:{idempotency_key}'
        with transaction.atomic():
            existing = WalletOperation.objects.filter(idempotency_key=key).first()
            if existing:
                from apps.withdrawals.models import Withdrawal
                withdrawal = Withdrawal.objects.get(wallet_operation=existing)
                if withdrawal.token_amount != token_amount:
                    raise DuplicateIdempotencyKey('Idempotency key belongs to another request.')
                return withdrawal, True
            wallet = _lock_wallets(user)[user.pk]
            existing = WalletOperation.objects.filter(idempotency_key=key).first()
            if existing:
                from apps.withdrawals.models import Withdrawal
                withdrawal = Withdrawal.objects.get(wallet_operation=existing)
                if withdrawal.token_amount != token_amount:
                    raise DuplicateIdempotencyKey('Idempotency key belongs to another request.')
                return withdrawal, True
            _require_active(wallet)
            if wallet.earning_balance < token_amount:
                raise InsufficientBalance('Insufficient available earnings.')
            from apps.withdrawals.models import Withdrawal
            operation = _create_operation(
                user, WalletOperation.Kind.WITHDRAWAL_RESERVE, key,
                metadata={'token_amount': token_amount},
            )
            withdrawal = Withdrawal.objects.create(
                user=user,
                token_amount=token_amount,
                inr_amount=tokens_to_inr(token_amount),
                idempotency_key=idempotency_key,
                wallet_operation=operation,
                **bank_details,
            )
            _record_entry(operation, wallet, earning_delta=-token_amount)
            return withdrawal, False

    @staticmethod
    def complete_withdrawal(*, withdrawal, processed_by):
        with transaction.atomic():
            from apps.withdrawals.models import Withdrawal
            locked = Withdrawal.objects.select_for_update().get(pk=withdrawal.pk)
            if locked.status == Withdrawal.Status.COMPLETED:
                return locked
            if locked.status in (Withdrawal.Status.FAILED, Withdrawal.Status.CANCELLED):
                raise WalletError('A failed or cancelled withdrawal cannot be completed.')
            if locked.status != Withdrawal.Status.PROCESSING:
                raise WalletError('A withdrawal must be marked processing before completion.')
            wallet = _lock_wallets(locked.user)[locked.user_id]
            operation_key = f'withdrawal-complete:{locked.pk}'
            operation = _create_operation(
                locked.user, WalletOperation.Kind.WITHDRAWAL_COMPLETE, operation_key,
                reference_id=locked.transaction_ref,
            )
            _record_entry(
                operation, wallet, withdrawn_delta=locked.token_amount
            )
            locked.status = Withdrawal.Status.COMPLETED
            locked.processed_by = processed_by
            locked.processed_at = timezone.now()
            locked.save(update_fields=['status', 'processed_by', 'processed_at'])
            return locked

    @staticmethod
    def fail_withdrawal(*, withdrawal, processed_by, reason):
        with transaction.atomic():
            from apps.withdrawals.models import Withdrawal
            locked = Withdrawal.objects.select_for_update().get(pk=withdrawal.pk)
            if locked.status == Withdrawal.Status.FAILED:
                return locked
            if locked.status in (Withdrawal.Status.COMPLETED, Withdrawal.Status.CANCELLED):
                raise WalletError('A completed or cancelled withdrawal cannot be refunded.')
            wallet = _lock_wallets(locked.user)[locked.user_id]
            operation = _create_operation(
                locked.user,
                WalletOperation.Kind.WITHDRAWAL_REFUND,
                f'withdrawal-refund:{locked.pk}',
                reference_id=str(locked.pk),
            )
            _record_entry(operation, wallet, earning_delta=locked.token_amount)
            locked.status = Withdrawal.Status.FAILED
            locked.failure_reason = reason
            locked.processed_by = processed_by
            locked.processed_at = timezone.now()
            locked.save(update_fields=[
                'status', 'failure_reason', 'processed_by', 'processed_at',
            ])
            return locked


def daily_reward_status(*, user):
    """Read-only daily reward summary (no crediting, no log writes).

    Streak semantics mirror claim_daily_reward exactly:
      - claimed today        → streak = today's log streak_day
      - claimed yesterday    → streak = yesterday streak_day + 1 (projected)
      - otherwise / no logs  → streak = 1 (fresh streak)
    """
    today = timezone.localdate()
    latest = DailyRewardLog.objects.filter(user=user).order_by(
        '-reward_date'
    ).first()
    claimed_today = bool(latest and latest.reward_date == today)
    if claimed_today:
        streak = latest.streak_day
    elif latest and latest.reward_date == today - timedelta(days=1):
        streak = latest.streak_day + 1
    else:
        streak = 1
    tokens = daily_reward_tokens(streak)
    return {
        'available': not claimed_today,
        'already_claimed_today': claimed_today,
        'streak': streak,
        'today_reward_tokens': tokens,
        'base_tokens': DAILY_REWARD_BASE_TOKENS,
        'bonus_tokens': tokens - DAILY_REWARD_BASE_TOKENS,
        'next_bonus_streak_day': (
            (streak // DAILY_REWARD_BONUS_EVERY_STREAK_DAYS + 1)
            * DAILY_REWARD_BONUS_EVERY_STREAK_DAYS
        ),
        'bonus_every_streak_days': DAILY_REWARD_BONUS_EVERY_STREAK_DAYS,
        'last_claim_date': latest.reward_date.isoformat() if latest else None,
    }


def _require_pending_wallet(wallet):
    if wallet.status != Wallet.Status.PENDING_REVIEW:
        raise WalletError('Wallet is not pending reconciliation.')
