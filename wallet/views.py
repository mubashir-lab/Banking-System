import logging
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.middleware.csrf import get_token
from django.shortcuts import render
from django.utils import timezone
from django.conf import settings
from django.db import IntegrityError, transaction
from django_ratelimit.decorators import ratelimit
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework import status
from .models import LegacyUser, Transaction, Wallet
from .serializers import MoneySerializer, TransactionSerializer, TransferSerializer, WalletSerializer
from .services import cash_operation, reference, transfer

logger = logging.getLogger("wallet")

def dashboard(request):
    return render(request, "dashboard.html")

@api_view(["GET"])
@permission_classes([AllowAny])
def csrf(request):
    return Response({"detail": "CSRF cookie set."}, headers={"X-CSRFToken": get_token(request)})

@api_view(["POST"])
@permission_classes([AllowAny])
@ratelimit(key="ip", rate="5/m", method="POST", block=True)
def register(request):
    data = request.data
    if set(data) - {"name", "email", "password", "confirm_password"}:
        return Response({"detail": "Invalid fields."}, status=400)
    name, email, password = data.get("name", "").strip(), data.get("email", "").strip().lower(), data.get("password", "")
    if data.get("confirm_password", password) != password:
        return Response({"detail": "Passwords do not match."}, status=400)
    try:
        validate_email(email)
        validate_password(password)
    except DjangoValidationError:
        return Response({"detail": "Invalid registration details."}, status=400)
    if not name or len(name) > 150:
        return Response({"detail": "Invalid registration details."}, status=400)
    if LegacyUser.objects.filter(email__iexact=email).exists():
        return Response({"detail": "Registration could not be completed."}, status=400)
    now = timezone.now()
    try:
        with transaction.atomic():
            user = LegacyUser.objects.create(name=name, email=email, password=make_password(password), status="ACTIVE", created_at=now, updated_at=now)
            Wallet.objects.create(user=user, balance=0, currency=settings.WALLET_DEFAULT_CURRENCY, status="ACTIVE", created_at=now, updated_at=now)
    except IntegrityError:
        return Response({"detail": "Registration could not be completed. Email may already be registered."}, status=400)
    request.session.cycle_key(); request.session["wallet_user_id"] = user.id
    logger.info("registration_success user_id=%s", user.id)
    return Response({"detail": "Registered."}, status=status.HTTP_201_CREATED)

@api_view(["POST"])
@permission_classes([AllowAny])
@ratelimit(key="ip", rate="5/m", method="POST", block=True)
def login(request):
    if set(request.data) - {"email", "password"}:
        return Response({"detail": "Invalid credentials."}, status=400)
    email, password = request.data.get("email", "").strip().lower(), request.data.get("password", "")
    user = LegacyUser.objects.filter(email__iexact=email).first()
    if not user or not user.is_active or not check_password(password, user.password):
        logger.warning("login_failed")
        return Response({"detail": "Invalid credentials."}, status=401)
    request.session.cycle_key(); request.session["wallet_user_id"] = user.id
    logger.info("login_success user_id=%s", user.id)
    return Response({"detail": "Logged in."})

@api_view(["POST"])
def logout(request):
    logger.info("logout user_id=%s", request.user.id); request.session.flush()
    return Response({"detail": "Logged out."})

@api_view(["GET", "PATCH"])
def profile(request):
    if request.method == "PATCH":
        if set(request.data) - {"name"} or not isinstance(request.data.get("name"), str) or not request.data["name"].strip():
            return Response({"detail": "Invalid profile details."}, status=400)
        request.user.name = request.data["name"].strip()[:150]
        request.user.save(update_fields=["name"])
    return Response({"name": request.user.name, "email": request.user.email})

@api_view(["GET"])
def wallet(request):
    obj = Wallet.objects.filter(user_id=request.user.id).first()
    if not obj: return Response({"detail": "Wallet not found."}, status=404)
    return Response(WalletSerializer(obj).data)

@api_view(["GET"])
@ratelimit(key="user_or_ip", rate="120/h", method="GET", block=True)
def transactions(request):
    rows = Transaction.objects.filter(source_wallet__user_id=request.user.id) | Transaction.objects.filter(destination_wallet__user_id=request.user.id)
    params = request.query_params
    if params.get("reference"): rows = rows.filter(reference__icontains=params["reference"][:64])
    if params.get("type"): rows = rows.filter(type=params["type"][:30])
    if params.get("status"): rows = rows.filter(status=params["status"][:20])
    for key, lookup in (("from", "created_at__date__gte"), ("to", "created_at__date__lte"), ("min_amount", "amount__gte"), ("max_amount", "amount__lte")):
        if params.get(key): rows = rows.filter(**{lookup: params[key]})
    page = max(1, int(params.get("page", 1))) if params.get("page", "1").isdigit() else 1
    data = TransactionSerializer(rows.order_by("-created_at")[(page-1)*25:page*25], many=True).data
    return Response({"results": data, "page": page})

@api_view(["GET"])
def transaction_detail(request, pk):
    obj = (Transaction.objects.filter(pk=pk, source_wallet__user_id=request.user.id) | Transaction.objects.filter(pk=pk, destination_wallet__user_id=request.user.id)).first()
    if not obj: return Response({"detail": "Not found."}, status=404)
    return Response(TransactionSerializer(obj).data)


@api_view(["POST"])
@ratelimit(key="user_or_ip", rate="10/h", method="POST", block=True)
def transfers(request):
    try:
        # Debug logs
        logger.error("TRANSFER DEBUG: entered transfers view")
        logger.error("TRANSFER DEBUG: request data=%s", request.data)

        serializer = TransferSerializer(data=request.data)
        logger.error("TRANSFER DEBUG: serializer created")

        try:
            serializer.is_valid(raise_exception=True)
        except Exception:
            logger.exception("TRANSFER DEBUG: serializer validation failed")
            raise

        logger.error(
            "TRANSFER DEBUG: validation successful: %s",
            serializer.validated_data
        )

        payload = serializer.validated_data.copy()

        # FIX: API uses "receiver", service expects "receiver_email"
        payload["receiver_email"] = payload.pop("receiver")

        # Generate reference if not provided
        payload["reference"] = payload.get("reference") or reference(request, "TRF")

        logger.error(
            "TRANSFER DEBUG: calling services.transfer reference=%s receiver_email=%s amount=%s",
            payload["reference"],
            payload["receiver_email"],
            payload["amount"],
        )

        tx, created = transfer(
            sender=request.user,
            **payload
        )

        logger.error(
            "TRANSFER DEBUG: services.transfer returned transaction_id=%s created=%s",
            tx.id,
            created
        )

        response_data = TransactionSerializer(tx).data

        logger.error(
            "TRANSFER DEBUG: response created transaction_id=%s",
            tx.id
        )

        return Response(response_data, status=201 if created else 200)

    except Exception:
        logger.exception("UNHANDLED TRANSFER VIEW ERROR")
        raise
@api_view(["POST"])
@ratelimit(key="user_or_ip", rate="10/h", method="POST", block=True)
def deposit(request):
    serializer = MoneySerializer(data=request.data); serializer.is_valid(raise_exception=True)
    tx, created = cash_operation(user=request.user, amount=serializer.validated_data["amount"], description=serializer.validated_data.get("description", ""), reference=reference(request, "DEP"), kind="DEPOSIT")
    return Response({"detail": "Deposit successful." if created else "Duplicate request returned.", "transaction": TransactionSerializer(tx).data}, status=201 if created else 200)

@api_view(["POST"])
@ratelimit(key="user_or_ip", rate="10/h", method="POST", block=True)
def withdraw(request):
    serializer = MoneySerializer(data=request.data); serializer.is_valid(raise_exception=True)
    tx, created = cash_operation(user=request.user, amount=serializer.validated_data["amount"], description=serializer.validated_data.get("description", ""), reference=reference(request, "WDR"), kind="WITHDRAWAL")
    return Response({"detail": "Withdrawal successful." if created else "Duplicate request returned.", "transaction": TransactionSerializer(tx).data}, status=201 if created else 200)
