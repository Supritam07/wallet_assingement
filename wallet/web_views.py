from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from decimal import InvalidOperation
from django.shortcuts import redirect, render
from .api_views import DepositView
from .models import EventLog, Operation, Wallet
from .services import BusinessError, make_operation

def register(request):
    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "")
        errors = []
        try:
            User._meta.get_field("username").clean(username, None)
        except ValidationError as exc:
            errors.extend(exc.messages)
        if username and User.objects.filter(username=username).exists():
            errors.append("That username is already taken.")
        try:
            validate_password(password, user=User(username=username))
        except ValidationError as exc:
            errors.extend(exc.messages)

        if errors:
            for error in errors:
                messages.error(request, error)
        else:
            User.objects.create_user(username=username, password=password)
            user = authenticate(request, username=username, password=password)
            login(request, user)
            return redirect("dashboard")
    return render(request, "wallet/register.html")

def login_view(request):
    if request.method == "POST":
        user = authenticate(request, username=request.POST.get("username", ""), password=request.POST.get("password", ""))
        if user:
            login(request, user)
            return redirect("dashboard")
        messages.error(request, "Invalid username or password.")
    return render(request, "wallet/login.html")

def logout_view(request):
    logout(request)
    return redirect("login")

@login_required
def dashboard(request):
    wallet = Wallet.objects.get(user=request.user)
    return render(request, "wallet/dashboard.html", {"wallet": wallet,
        "operations": Operation.objects.filter(owner=request.user)[:20], "logs": EventLog.objects.filter(owner=request.user)[:30]})

@login_required
def _queue(request, kind):
    try:
        amount = request.POST.get("amount", "")
        key = request.POST.get("idempotency_key", "").strip()
        if not key:
            import uuid
            key = str(uuid.uuid4())
        recipient = None
        if kind == Operation.Kind.TRANSFER:
            recipient_user = User.objects.get(username=request.POST.get("recipient_username", ""), is_active=True)
            recipient = recipient_user.wallet
        op, duplicate = make_operation(owner=request.user, kind=kind, amount=amount, key=key, recipient=recipient)
        messages.success(request, f"Queued operation {op.pk} ({op.status}).")
    except (ValueError, InvalidOperation, User.DoesNotExist, BusinessError) as exc:
        EventLog.objects.create(owner=request.user, level="WARNING", event="VALIDATION_FAILED", message=str(exc))
        messages.error(request, str(exc))
    return redirect("dashboard")

@login_required
def deposit(request):
    if request.method == "POST":
        return _queue(request, Operation.Kind.DEPOSIT)
    return redirect("dashboard")

@login_required
def transfer(request):
    if request.method == "POST":
        return _queue(request, Operation.Kind.TRANSFER)
    return redirect("dashboard")
