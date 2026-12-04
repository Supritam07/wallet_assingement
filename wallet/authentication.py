from datetime import datetime, timezone

from django.utils import timezone as django_timezone
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer, TokenRefreshSerializer
from rest_framework_simplejwt.tokens import RefreshToken

from .models import TokenSession


def _token_expiry(token):
    return datetime.fromtimestamp(token["exp"], tz=timezone.utc)


class SessionJWTAuthentication(JWTAuthentication):
    """Require a live server-side session for every access-token request."""

    def get_user(self, validated_token):
        user = super().get_user(validated_token)
        session_id = validated_token.get("sid")
        if not session_id or not TokenSession.objects.filter(
            pk=session_id,
            user=user,
            revoked_at__isnull=True,
            expires_at__gt=django_timezone.now(),
        ).exists():
            raise AuthenticationFailed("Session expired or revoked. Please sign in again.", code="session_invalid")
        return user


class SessionTokenObtainPairSerializer(TokenObtainPairSerializer):
    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        session = TokenSession.objects.create(user=user, expires_at=_token_expiry(token))
        token["sid"] = str(session.pk)
        return token


class SessionTokenRefreshSerializer(TokenRefreshSerializer):
    def validate(self, attrs):
        try:
            refresh = RefreshToken(attrs["refresh"])
        except TokenError:
            # Let Simple JWT return its standard invalid/expired-token response.
            return super().validate(attrs)

        session_id = refresh.get("sid")
        user_id = refresh.get("user_id")
        session = TokenSession.objects.filter(
            pk=session_id,
            user_id=user_id,
            revoked_at__isnull=True,
            expires_at__gt=django_timezone.now(),
        ).first()
        if session is None:
            from rest_framework import serializers

            raise serializers.ValidationError({"refresh": "Session expired or revoked. Please sign in again."})

        data = super().validate(attrs)
        if "refresh" in data:
            rotated_refresh = RefreshToken(data["refresh"])
            session.expires_at = _token_expiry(rotated_refresh)
            session.save(update_fields=["expires_at"])
        return data
