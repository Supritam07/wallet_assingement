from rest_framework import generics, status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import extend_schema
from .models import EventLog, Operation, Statement
from .serializers import (
    BalanceResponseSerializer,
    EventLogResponseSerializer,
    OperationAcceptedSerializer,
    OperationDetailResponseSerializer,
    OperationListResponseSerializer,
    OperationSerializer,
    RegistrationSerializer,
    StatementAcceptedSerializer,
    StatementResponseSerializer,
    StatementSerializer,
    TransferSerializer,
)
from .services import BusinessError, make_operation
from .models import Wallet
from .tasks import execute_statement

class RegisterView(generics.CreateAPIView):
    permission_classes = []
    authentication_classes = []
    serializer_class = RegistrationSerializer

class BalanceView(APIView):
    @extend_schema(responses=BalanceResponseSerializer)
    def get(self, request):
        wallet = Wallet.objects.get(user=request.user)
        return Response({"balance": str(wallet.balance)})

class DepositView(APIView):
    @extend_schema(request=OperationSerializer, responses={202: OperationAcceptedSerializer})
    def post(self, request):
        serializer = OperationSerializer(data=request.data)
        if not serializer.is_valid():
            EventLog.objects.create(owner=request.user, level="WARNING", event="VALIDATION_FAILED", message=str(serializer.errors))
            raise ValidationError(serializer.errors)
        return self.enqueue(request, Operation.Kind.DEPOSIT, serializer.validated_data)
    @staticmethod
    def enqueue(request, kind, values, recipient=None):
        key = values["idempotency_key"].strip()
        if not key:
            raise ValidationError({"idempotency_key": "This field may not be blank."})
        try:
            op, duplicate = make_operation(owner=request.user, kind=kind, amount=values["amount"], key=key, recipient=recipient)
        except BusinessError as exc:
            raise ValidationError({"idempotency_key": str(exc)})
        return Response({"id": str(op.pk), "status": op.status, "duplicate": duplicate}, status=status.HTTP_202_ACCEPTED)

class TransferView(DepositView):
    @extend_schema(request=TransferSerializer, responses={202: OperationAcceptedSerializer})
    def post(self, request):
        serializer = TransferSerializer(data=request.data, context={"request": request})
        if not serializer.is_valid():
            EventLog.objects.create(owner=request.user, level="WARNING", event="VALIDATION_FAILED", message=str(serializer.errors))
            raise ValidationError(serializer.errors)
        recipient = serializer.validated_data.pop("recipient_username").wallet
        return self.enqueue(request, Operation.Kind.TRANSFER, serializer.validated_data, recipient)

class OperationDetailView(APIView):
    @extend_schema(responses=OperationDetailResponseSerializer)
    def get(self, request, operation_id):
        try:
            op = Operation.objects.get(pk=operation_id, owner=request.user)
        except Operation.DoesNotExist:
            from rest_framework.exceptions import NotFound
            raise NotFound()
        return Response({"id": str(op.pk), "type": op.kind, "amount": str(op.amount), "status": op.status,
                         "error": op.error, "created_at": op.created_at, "logs": list(op.logs.values("event", "level", "message", "created_at"))})

class OperationListView(APIView):
    @extend_schema(responses=OperationListResponseSerializer(many=True))
    def get(self, request):
        data = Operation.objects.filter(owner=request.user).values("id", "kind", "amount", "status", "error", "created_at")
        return Response(list(data))

class StatementCreateView(APIView):
    @extend_schema(request=StatementSerializer, responses={202: StatementAcceptedSerializer})
    def post(self, request):
        serializer = StatementSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        statement = Statement.objects.create(owner=request.user, filters={k: v.isoformat() if hasattr(v, "isoformat") else v for k, v in serializer.validated_data.items()})
        from django.db import transaction
        transaction.on_commit(lambda: execute_statement.delay(str(statement.pk)))
        return Response({"id": str(statement.pk), "status": statement.status}, status=status.HTTP_202_ACCEPTED)

class StatementDetailView(APIView):
    @extend_schema(responses=StatementResponseSerializer)
    def get(self, request, statement_id):
        try:
            statement = Statement.objects.get(pk=statement_id, owner=request.user)
        except Statement.DoesNotExist:
            from rest_framework.exceptions import NotFound
            raise NotFound()
        return Response({"id": str(statement.pk), "status": statement.status, "filters": statement.filters,
                         "payload": statement.payload, "error": statement.error, "created_at": statement.created_at})

class LogListView(APIView):
    @extend_schema(responses=EventLogResponseSerializer(many=True))
    def get(self, request):
        return Response(list(EventLog.objects.filter(owner=request.user).values("event", "level", "message", "created_at")[:200]))
