import hashlib
import json
from decimal import Decimal
from django.db import IntegrityError, transaction
from django.utils import timezone
from .models import EventLog, LedgerEntry, Operation, Statement, Wallet


class BusinessError(Exception):
    pass


def make_operation(*, owner, kind, amount, key, recipient=None):
    amount = Decimal(amount)
    request_data = {"kind": kind, "amount": format(amount, ".2f"), "recipient": recipient.pk if recipient else None}
    fingerprint = hashlib.sha256(json.dumps(request_data, sort_keys=True).encode()).hexdigest()
    try:
        with transaction.atomic():
            op = Operation.objects.create(owner=owner, kind=kind, amount=amount, idempotency_key=key,
                                          request_fingerprint=fingerprint, recipient=recipient)
            EventLog.objects.create(owner=owner, operation=op, event="PENDING", message="Operation queued")
            from .tasks import execute_operation
            transaction.on_commit(lambda: execute_operation.delay(str(op.pk)))
            return op, False
    except IntegrityError:
        op = Operation.objects.filter(owner=owner, idempotency_key=key).first()
        if not op:
            raise
        if op.request_fingerprint != fingerprint:
            raise BusinessError("Idempotency key was already used with a different request.")
        return op, True


def process_operation(operation_id):
    op = Operation.objects.get(pk=operation_id)
    try:
        with transaction.atomic():
            op = Operation.objects.select_for_update().get(pk=operation_id)
            if op.status in (Operation.Status.SUCCEEDED, Operation.Status.FAILED):
                return op
            op.status = Operation.Status.PROCESSING
            op.save(update_fields=["status", "updated_at"])
            EventLog.objects.create(owner=op.owner, operation=op, event="PROCESSING", message="Worker started")
            sender = Wallet.objects.select_for_update().get(user=op.owner)
            amount = op.amount
            if amount <= 0:
                raise BusinessError("Amount must be greater than zero.")
            if op.kind == Operation.Kind.DEPOSIT:
                sender.balance += amount
                sender.save(update_fields=["balance", "updated_at"])
                LedgerEntry.objects.create(operation=op, wallet=sender, amount=amount, balance_after=sender.balance)
            else:
                recipient = Wallet.objects.select_for_update().get(pk=op.recipient_id)
                if recipient.pk == sender.pk:
                    raise BusinessError("Self-transfers are not allowed.")
                if sender.balance < amount:
                    raise BusinessError("Insufficient funds.")
                new_balance = sender.balance - amount
                if new_balance <= 0:
                    raise BusinessError("A transfer must leave a positive sender balance.")
                sender.balance = new_balance
                sender.save(update_fields=["balance", "updated_at"])
                recipient.balance += amount
                recipient.save(update_fields=["balance", "updated_at"])
                LedgerEntry.objects.create(operation=op, wallet=sender, amount=-amount, balance_after=sender.balance)
                LedgerEntry.objects.create(operation=op, wallet=recipient, amount=amount, balance_after=recipient.balance)
            op.status = Operation.Status.SUCCEEDED
            op.save(update_fields=["status", "updated_at"])
            EventLog.objects.create(owner=op.owner, operation=op, event="SUCCEEDED", message="Operation completed")
        return op
    except Exception as exc:
        # The atomic block rolls back any partial debit/credit before failure is recorded.
        op = Operation.objects.get(pk=operation_id)
        op.status = Operation.Status.FAILED
        op.error = str(exc)
        op.save(update_fields=["status", "error", "updated_at"])
        EventLog.objects.create(owner=op.owner, operation=op, level="ERROR", event="FAILED", message=str(exc))
        return op


def generate_statement(statement_id):
    statement = Statement.objects.get(pk=statement_id)
    statement.status = Operation.Status.PROCESSING
    statement.save(update_fields=["status"])
    try:
        query = LedgerEntry.objects.filter(wallet__user=statement.owner).select_related("operation")
        start, end, kind = (statement.filters.get(k) for k in ("start", "end", "type"))
        if start:
            query = query.filter(created_at__date__gte=start)
        if end:
            query = query.filter(created_at__date__lte=end)
        if kind:
            query = query.filter(operation__kind=kind)
        statement.payload = {"statement_id": str(statement.pk), "generated_at": timezone.now().isoformat(),
                             "transactions": [{"operation_id": str(e.operation_id), "type": e.operation.kind,
                                               "amount": str(e.amount), "balance_after": str(e.balance_after),
                                               "created_at": e.created_at.isoformat()} for e in query.order_by("created_at")]}
        statement.status = Operation.Status.SUCCEEDED
        statement.completed_at = timezone.now()
    except Exception as exc:
        statement.status = Operation.Status.FAILED
        statement.error = str(exc)
    statement.save()
    EventLog.objects.create(owner=statement.owner, event="STATEMENT_" + statement.status, message=str(statement.pk))
    return statement
