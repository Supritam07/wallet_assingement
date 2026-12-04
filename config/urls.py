from django.contrib import admin
from django.urls import include, path
from rest_framework.permissions import AllowAny
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from wallet.auth_views import SessionTokenObtainPairView, SessionTokenRefreshView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/schema/", SpectacularAPIView.as_view(authentication_classes=[], permission_classes=[AllowAny]), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema", authentication_classes=[], permission_classes=[AllowAny]), name="swagger-ui"),
    path("api/auth/token/", SessionTokenObtainPairView.as_view(), name="token_obtain_pair"),
    path("api/auth/token/refresh/", SessionTokenRefreshView.as_view(), name="token_refresh"),
    path("api/", include("wallet.urls")),
    path("", include("wallet.web_urls")),
]
