import json
import threading
from unittest.mock import patch

from django.db import close_old_connections, connection
from django.test import TestCase, TransactionTestCase
from django.test.utils import skipUnless
from rest_framework.test import APIClient

from apps.kyc.models import KycRequest
from apps.payments.models import Payment
from apps.users.models import BondlyUser
from apps.wallet.models import Wallet, WalletOperation, WalletTransaction
from apps.wallet.services import (
    InsufficientBalance, WalletNotActive, WalletService,
)
from apps.withdrawals.models import Withdrawal


def make_wallet_user(uid, *, role='listener', tokens=0, earnings=0):
    user = BondlyUser.objects.create(
        firebase_uid=uid,
        email=f'{uid}@test.com',
        role=role,
    )
    wallet = Wallet.objects.create(
        user=user,
        status=Wallet.Status.ACTIVE,
        token_balance=tokens,
        earning_balance=earnings,
    )
    return user, wallet


class WalletServiceTests(TestCase):
    def test_insufficient_balance_gift_does_not_change_wallets(self):
        sender, sender_wallet = make_wallet_user('gift-poor', tokens=9)
        speaker, speaker_wallet = make_wallet_user('gift-speaker', role='speaker')

        with self.assertRaises(InsufficientBalance):
            WalletService.send_gift(
                sender=sender, speaker=speaker, gift_id='rose',
                idempotency_key='attempt-1', room_id='room-1',
            )

        sender_wallet.refresh_from_db()
        speaker_wallet.refresh_from_db()
        self.assertEqual(sender_wallet.token_balance, 9)
        self.assertEqual(speaker_wallet.earning_balance, 0)
        self.assertFalse(WalletOperation.objects.exists())

    def test_gift_debits_listener_and_credits_speaker_once(self):
        sender, sender_wallet = make_wallet_user('gift-sender', tokens=20)
        speaker, speaker_wallet = make_wallet_user('gift-recipient', role='speaker')
        kwargs = dict(
            sender=sender, speaker=speaker, gift_id='rose',
            idempotency_key='gift-request-1', room_id='room-1',
        )

        operation = WalletService.send_gift(**kwargs)
        duplicate = WalletService.send_gift(**kwargs)

        sender_wallet.refresh_from_db()
        speaker_wallet.refresh_from_db()
        self.assertEqual(operation.pk, duplicate.pk)
        self.assertEqual(sender_wallet.token_balance, 10)
        self.assertEqual(speaker_wallet.earning_balance, 5)
        self.assertEqual(WalletTransaction.objects.filter(operation=operation).count(), 2)

    def test_daily_reward_duplicate_only_credits_once(self):
        user, wallet = make_wallet_user('reward-user')

        first, _, already_claimed = WalletService.claim_daily_reward(user=user)
        second, _, duplicate = WalletService.claim_daily_reward(user=user)

        wallet.refresh_from_db()
        self.assertFalse(already_claimed)
        self.assertTrue(duplicate)
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(wallet.token_balance, 10)
        self.assertEqual(
            WalletOperation.objects.filter(kind=WalletOperation.Kind.DAILY_REWARD).count(),
            1,
        )

    def test_payment_credit_is_idempotent(self):
        user, wallet = make_wallet_user('payment-user')
        payment = Payment.objects.create(
            user=user,
            razorpay_order_id='order-wallet-test',
            package_id='starter',
            tokens=50,
            amount_paise=4900,
        )

        first = WalletService.credit_payment(payment=payment)
        second = WalletService.credit_payment(payment=payment)

        wallet.refresh_from_db()
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(wallet.token_balance, 50)
        self.assertEqual(WalletTransaction.objects.filter(operation=first).count(), 1)

    def test_pending_wallet_payment_is_recorded_but_not_spendable(self):
        user = BondlyUser.objects.create(firebase_uid='pending-payment-user')
        wallet = Wallet.objects.create(user=user)
        payment = Payment.objects.create(
            user=user,
            razorpay_order_id='order-pending-wallet-test',
            package_id='starter',
            tokens=50,
            amount_paise=4900,
        )

        WalletService.credit_payment(payment=payment)

        wallet.refresh_from_db()
        self.assertEqual(wallet.status, Wallet.Status.PENDING_REVIEW)
        self.assertEqual(wallet.token_balance, 50)
        with self.assertRaises(WalletNotActive):
            WalletService.claim_daily_reward(user=user)

    def test_opening_balance_reconciliation_preserves_new_ledger_credits(self):
        from django.contrib.auth import get_user_model

        user = BondlyUser.objects.create(firebase_uid='reconcile-user')
        wallet = Wallet.objects.create(user=user)
        payment = Payment.objects.create(
            user=user,
            razorpay_order_id='order-before-reconcile',
            package_id='starter',
            tokens=50,
            amount_paise=4900,
        )
        WalletService.credit_payment(payment=payment)
        reviewer = get_user_model().objects.create_user(
            username='finance-reviewer', password='unused'
        )

        WalletService.reconcile_opening_balance(
            user=user, tokens=125, earnings=20, source_reference='review-2026-001',
            reviewer=reviewer,
        )

        wallet.refresh_from_db()
        self.assertEqual(wallet.status, Wallet.Status.ACTIVE)
        self.assertEqual(wallet.token_balance, 175)
        self.assertEqual(wallet.earning_balance, 20)


class WalletApiTests(TestCase):
    def setUp(self):
        self.speaker, self.wallet = make_wallet_user(
            'withdraw-speaker', role='speaker', earnings=2000
        )
        self.speaker.kyc_status = BondlyUser.KycStatus.APPROVED
        self.speaker.save(update_fields=['kyc_status'])
        KycRequest.objects.create(
            user=self.speaker,
            status=KycRequest.Status.APPROVED,
            bank_name='SBI',
            bank_account_last4='1234',
            ifsc_code='SBIN0001234',
            upi_id='speaker@sbi',
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.speaker)

    def test_withdrawal_reserves_funds_and_is_idempotent(self):
        payload = {'token_amount': 1000, 'idempotency_key': 'withdraw-1'}
        first = self.client.post(
            '/api/withdrawals/request/', data=json.dumps(payload),
            content_type='application/json',
        )
        duplicate = self.client.post(
            '/api/withdrawals/request/', data=json.dumps(payload),
            content_type='application/json',
        )

        self.wallet.refresh_from_db()
        self.assertEqual(first.status_code, 201)
        self.assertEqual(duplicate.status_code, 200)
        self.assertEqual(self.wallet.earning_balance, 1000)
        self.assertEqual(Withdrawal.objects.filter(user=self.speaker).count(), 1)

    def test_insufficient_earnings_reject_withdrawal(self):
        self.wallet.earning_balance = 0
        self.wallet.save(update_fields=['earning_balance'])
        response = self.client.post(
            '/api/withdrawals/request/',
            data=json.dumps({'token_amount': 1000, 'idempotency_key': 'withdraw-empty'}),
            content_type='application/json',
        )
        self.wallet.refresh_from_db()
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.wallet.earning_balance, 0)
        self.assertFalse(Withdrawal.objects.filter(user=self.speaker).exists())

    def test_failed_withdrawal_refunds_exactly_once(self):
        response = self.client.post(
            '/api/withdrawals/request/',
            data=json.dumps({'token_amount': 1000, 'idempotency_key': 'withdraw-fail'}),
            content_type='application/json',
        )
        withdrawal = Withdrawal.objects.get(pk=response.json()['data']['id'])

        WalletService.fail_withdrawal(
            withdrawal=withdrawal, processed_by='admin', reason='Bank rejected transfer.'
        )
        WalletService.fail_withdrawal(
            withdrawal=withdrawal, processed_by='admin', reason='Retry must not refund twice.'
        )

        self.wallet.refresh_from_db()
        withdrawal.refresh_from_db()
        self.assertEqual(withdrawal.status, Withdrawal.Status.FAILED)
        self.assertEqual(self.wallet.earning_balance, 2000)
        self.assertEqual(
            WalletOperation.objects.filter(
                kind=WalletOperation.Kind.WITHDRAWAL_REFUND
            ).count(),
            1,
        )

    def test_unauthenticated_financial_mutation_is_rejected(self):
        response = APIClient().post(
            '/api/wallet/gifts/',
            data=json.dumps({
                'speaker_uid': 'withdraw-speaker',
                'room_id': 'room-1',
                'gift_id': 'rose',
                'idempotency_key': 'unauthenticated',
            }),
            content_type='application/json',
        )
        self.assertIn(response.status_code, (401, 403))


class WalletConcurrencyTests(TransactionTestCase):
    reset_sequences = True

    @skipUnless(connection.features.has_select_for_update,
                'Database backend does not support row-level SELECT FOR UPDATE.')
    def test_concurrent_gifts_cannot_overspend(self):
        sender, wallet = make_wallet_user('concurrent-sender', tokens=15)
        speaker, _ = make_wallet_user('concurrent-speaker', role='speaker')
        barrier = threading.Barrier(2)
        outcomes = []

        def send(key):
            close_old_connections()
            try:
                barrier.wait(timeout=5)
                WalletService.send_gift(
                    sender=BondlyUser.objects.get(pk=sender.pk),
                    speaker=BondlyUser.objects.get(pk=speaker.pk),
                    gift_id='heart',
                    idempotency_key=key,
                    room_id='room-1',
                )
                outcomes.append('success')
            except InsufficientBalance:
                outcomes.append('insufficient')
            finally:
                close_old_connections()

        threads = [
            threading.Thread(target=send, args=(f'concurrent-{index}',))
            for index in range(2)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)

        wallet.refresh_from_db()
        self.assertCountEqual(outcomes, ['success', 'insufficient'])
        self.assertEqual(wallet.token_balance, 0)
