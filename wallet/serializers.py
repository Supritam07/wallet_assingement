from decimal import Decimal
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers
from .models import Operation

User = get_user_model()

class RegistrationSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, trim_whitespace=False)
    class Meta:
        model = User
        fields = ["username", "email", "password"]

    def validate(self, attrs):
        user = User(username=attrs.get("username", ""), email=attrs.get("email", ""))
        try:
            validate_password(attrs["password"], user=user)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"password": exc.messages})
        return attrs

    def create(self, validated_data):
        return User.objects.create_user(**validated_data)

class OperationSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=18, decimal_places=2, min_value=Decimal("0.01"))
    idempotency_key = serializers.CharField(max_length=128)

class BalanceResponseSerializer(serializers.Serializer):
    balance = serializers.CharField()

class OperationAcceptedSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    status = serializers.CharField()
    duplicate = serializers.BooleanField()

class EventLogResponseSerializer(serializers.Serializer):
    event = serializers.CharField()
    level = serializers.CharField()
    message = serializers.CharField()
    created_at = serializers.DateTimeField()

class OperationListResponseSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    kind = serializers.CharField()
    amount = serializers.DecimalField(max_digits=18, decimal_places=2)
    status = serializers.CharField()
    error = serializers.CharField()
    created_at = serializers.DateTimeField()

class OperationDetailResponseSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    type = serializers.CharField()
    amount = serializers.DecimalField(max_digits=18, decimal_places=2)
    status = serializers.CharField()
    error = serializers.CharField()
    created_at = serializers.DateTimeField()
    logs = EventLogResponseSerializer(many=True)

class StatementAcceptedSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    status = serializers.CharField()

class StatementResponseSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    status = serializers.CharField()
    filters = serializers.JSONField()
    payload = serializers.JSONField(allow_null=True)
    error = serializers.CharField()
    created_at = serializers.DateTimeField()

class TransferSerializer(OperationSerializer):
    recipient_username = serializers.CharField(max_length=150)
    def validate_recipient_username(self, value):
        try:
            recipient = User.objects.get(username=value, is_active=True)
        except User.DoesNotExist:
            raise serializers.ValidationError("Recipient does not exist.")
        if recipient.pk == self.context["request"].user.pk:
            raise serializers.ValidationError("Self-transfers are not allowed.")
        return recipient

class StatementSerializer(serializers.Serializer):
    start = serializers.DateField(required=False)
    end = serializers.DateField(required=False)
    type = serializers.ChoiceField(choices=Operation.Kind.choices, required=False)
    def validate(self, attrs):
        if attrs.get("start") and attrs.get("end") and attrs["start"] > attrs["end"]:
            raise serializers.ValidationError("start must be on or before end")
        return attrs
