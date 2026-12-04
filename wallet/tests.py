from decimal import Decimal
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from django.contrib.auth.models import User
from django.db import close_old_connections
from django.test import TestCase, TransactionTestCase
from rest_framework.test import APIClient
from .models import EventLog, LedgerEntry, Operation, Wallet
from .services import BusinessError, make_operation, process_operation

class WalletServiceTests(TestCase):
    def setUp(self):
        self.alice = User.objects.create_user("alice", password="strong-password")
        self.bob = User.objects.create_user("bob", password="strong-password")
        self.alice.wallet.balance = Decimal("100.00")
        self.alice.wallet.save()

    @patch("wallet.tasks.execute_operation.delay")
    def test_successful_transfer_updates_balances_and_ledger(self, _delay):
        op, _ = make_operation(owner=self.alice, kind=Operation.Kind.TRANSFER, amount=Decimal("25.00"), key="ok-1", recipient=self.bob.wallet)
        result = process_operation(str(op.pk))
        self.alice.wallet.refresh_from_db()
        self.bob.wallet.refresh_from_db()
        self.assertEqual(result.status, Operation.Status.SUCCEEDED)
        self.assertEqual(self.alice.wallet.balance, Decimal("75.00"))
        self.assertEqual(self.bob.wallet.balance, Decimal("25.00"))
        self.assertEqual(LedgerEntry.objects.filter(operation=op).count(), 2)
        self.assertTrue(EventLog.objects.filter(operation=op, event="SUCCEEDED").exists())

    @patch("wallet.tasks.execute_operation.delay")
    def test_transfer_leaving_zero_is_refused_without_balance_change(self, _delay):
        op, _ = make_operation(owner=self.alice, kind=Operation.Kind.TRANSFER, amount=Decimal("100.00"), key="zero-1", recipient=self.bob.wallet)
        result = process_operation(str(op.pk))
        self.alice.wallet.refresh_from_db()
        self.bob.wallet.refresh_from_db()
        self.assertEqual(result.status, Operation.Status.FAILED)
        self.assertIn("positive", result.error)
        self.assertEqual(self.alice.wallet.balance, Decimal("100.00"))
        self.assertEqual(self.bob.wallet.balance, Decimal("0.00"))
        self.assertFalse(LedgerEntry.objects.filter(operation=op).exists())

    @patch("wallet.tasks.execute_operation.delay")
    def test_idempotent_deposit_creates_single_operation(self, _delay):
        first, duplicate1 = make_operation(owner=self.alice, kind=Operation.Kind.DEPOSIT, amount=Decimal("10.00"), key="same", recipient=None)
        second, duplicate2 = make_operation(owner=self.alice, kind=Operation.Kind.DEPOSIT, amount=Decimal("10.00"), key="same", recipient=None)
        self.assertFalse(duplicate1)
        self.assertTrue(duplicate2)
        self.assertEqual(first.pk, second.pk)
        process_operation(str(first.pk))
        self.alice.wallet.refresh_from_db()
        self.assertEqual(self.alice.wallet.balance, Decimal("110.00"))

    @patch("wallet.tasks.execute_operation.delay")
    def test_insufficient_transfer_fails_without_mutation(self, _delay):
        op, _ = make_operation(owner=self.alice, kind=Operation.Kind.TRANSFER, amount=Decimal("101.00"), key="insufficient", recipient=self.bob.wallet)
        process_operation(str(op.pk))
        self.alice.wallet.refresh_from_db()
        self.bob.wallet.refresh_from_db()
        self.assertEqual(Operation.objects.get(pk=op.pk).status, Operation.Status.FAILED)
        self.assertEqual(self.alice.wallet.balance, Decimal("100.00"))
        self.assertEqual(self.bob.wallet.balance, Decimal("0.00"))

    @patch("wallet.tasks.execute_operation.delay")
    def test_reusing_key_with_changed_payload_is_rejected(self, _delay):
        make_operation(owner=self.alice, kind=Operation.Kind.DEPOSIT, amount=Decimal("10.00"), key="same-key", recipient=None)
        with self.assertRaises(BusinessError):
            make_operation(owner=self.alice, kind=Operation.Kind.DEPOSIT, amount=Decimal("11.00"), key="same-key", recipient=None)

    def test_user_cannot_read_another_users_operation(self):
        op = Operation.objects.create(owner=self.alice, kind=Operation.Kind.DEPOSIT,
            amount=Decimal("5.00"), idempotency_key="private", request_fingerprint="x")
        client = APIClient()
        client.force_authenticate(user=self.bob)
        response = client.get(f"/api/operations/{op.pk}/")
        self.assertEqual(response.status_code, 404)

    def test_balance_always_uses_authenticated_user(self):
        client = APIClient()
        client.force_authenticate(user=self.bob)
        response = client.get("/api/balance/?user_id=%s" % self.alice.pk)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["balance"], "0.00")

class ConcurrentTransferTests(TransactionTestCase):
    reset_sequences = True
    def test_concurrent_transfers_conserve_total_money(self):
        users = [User.objects.create_user(f"user{i}", password="strong-password") for i in range(5)]
        users[0].wallet.balance = Decimal("100.00")
        users[0].wallet.save()
        def transfer(index):
            close_old_connections()
            owner = User.objects.get(pk=users[0].pk)
            recipient = Wallet.objects.get(user_id=users[index % 4 + 1].pk)
            with patch("wallet.tasks.execute_operation.delay"):
                op, _ = make_operation(owner=owner, kind=Operation.Kind.TRANSFER, amount=Decimal("10.00"), key=f"concurrent-{index}", recipient=recipient)
            process_operation(str(op.pk))
            close_old_connections()
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(transfer, range(4)))
        self.assertEqual(sum(Wallet.objects.values_list("balance", flat=True)), Decimal("100.00"))
        self.assertLessEqual(Operation.objects.filter(status=Operation.Status.SUCCEEDED).count(), 4)
