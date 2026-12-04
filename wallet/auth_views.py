from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView
from rest_framework.throttling import AnonRateThrottle, ScopedRateThrottle

from .authentication import SessionTokenObtainPairSerializer, SessionTokenRefreshSerializer


class SessionTokenObtainPairView(TokenObtainPairView):
    serializer_class = SessionTokenObtainPairSerializer
    throttle_scope = "auth"
    throttle_classes = [AnonRateThrottle, ScopedRateThrottle]


class SessionTokenRefreshView(TokenRefreshView):
    serializer_class = SessionTokenRefreshSerializer
    throttle_scope = "refresh"
    throttle_classes = [AnonRateThrottle, ScopedRateThrottle]
