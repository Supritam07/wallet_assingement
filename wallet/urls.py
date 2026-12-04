from django.urls import path
from . import api_views as views

urlpatterns = [path("auth/register/", views.RegisterView.as_view()), path("auth/logout/", views.LogoutView.as_view()), path("balance/", views.BalanceView.as_view()),
               path("deposits/", views.DepositView.as_view()), path("transfers/", views.TransferView.as_view()),
               path("operations/", views.OperationListView.as_view()), path("operations/<uuid:operation_id>/", views.OperationDetailView.as_view()),
               path("statements/", views.StatementCreateView.as_view()), path("statements/<uuid:statement_id>/", views.StatementDetailView.as_view()),
               path("logs/", views.LogListView.as_view())]
