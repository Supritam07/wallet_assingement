from django.urls import path
from . import web_views

urlpatterns = [path("register/", web_views.register, name="register"), path("login/", web_views.login_view, name="login"),
               path("logout/", web_views.logout_view, name="logout"), path("", web_views.dashboard, name="dashboard"),
               path("deposit/", web_views.deposit, name="web_deposit"), path("transfer/", web_views.transfer, name="web_transfer")]
