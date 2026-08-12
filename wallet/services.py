import logging
import secrets
from django.conf import settings
from django.db import connection, transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from .models import Transaction, Wallet

logger = logging.getLogger("wallet")

def reference(request, prefix):
    key = request.headers.get("Idempotency-Key", "").strip()
    if key and len(key) <= 64 and key.replace("-", "").replace("_", "").isalnum():
        return key
    return f"{prefix}-{timezone.now():%Y%m%d}-{secrets.token_hex(8).upper()}"

def _wallet(user, lock=True):
    query = Wallet.objects
    if lock: query = query.select_for_update()
    try: return query.get(user_id=user.id)
    except Wallet.DoesNotExist: raise ValidationError({"detail": "Wallet not found."})

def _active(wallet):
    if wallet.status.upper() != "ACTIVE": raise ValidationError({"detail": "Wallet is frozen."})

def _limit(wallet, kind, amount, daily_key, max_key):
    limits = settings.WALLET_LIMITS
    if amount > limits[max_key]: raise ValidationError({"detail": "Transaction exceeds the maximum limit."})
    today = timezone.localdate()
    used = Transaction.objects.filter(source_wallet=wallet, type=kind, status="COMPLETED", created_at__date=today).aggregate(total=Sum("amount"))["total"] or 0
    if used + amount > limits[daily_key]: raise ValidationError({"detail": "Daily limit exceeded."})

def cash_operation(*, user, amount, reference, description, kind):
    with transaction.atomic():
        wallet = _wallet(user); _active(wallet)
        prior = Transaction.objects.filter(reference=reference).first()
        if prior:
            if prior.source_wallet_id == wallet.id or prior.destination_wallet_id == wallet.id: return prior, False
            raise ValidationError({"detail": "Transaction reference already exists."})
        if kind == "WITHDRAWAL":
            _limit(wallet, kind, amount, "daily_withdrawal", "max_withdrawal")
            if wallet.balance < amount: raise ValidationError({"detail": "Insufficient balance."})
            wallet.balance -= amount; source, destination = wallet, None
        else:
            if amount > settings.WALLET_LIMITS["max_deposit"]: raise ValidationError({"detail": "Transaction exceeds the maximum limit."})
            wallet.balance += amount; source, destination = None, wallet
        wallet.save(update_fields=["balance"])
        tx = Transaction.objects.create(reference=reference, type=kind, status="COMPLETED", amount=amount, currency=wallet.currency, source_wallet=source, destination_wallet=destination, description=description, created_at=timezone.now(), updated_at=timezone.now())
        return tx, True
def transfer(*, sender, receiver_email, amount, reference, description=""):
    """Invoke the database-owned, locking transfer function using parameters only."""
    try:
        with transaction.atomic():
            # Lock sender before evaluating its daily limit;
            # the database function locks both balances.
            sender_wallet = Wallet.objects.select_for_update().get(
                user_id=sender.id
            )

            _active(sender_wallet)

            try:
                receiver = Wallet.objects.select_related("user").get(
                    user__email__iexact=receiver_email
                )
            except Wallet.DoesNotExist:
                raise ValidationError({
                    "detail": "Receiver not found."
                })

            _active(receiver)

            if sender_wallet.id == receiver.id:
                raise ValidationError({
                    "detail": "Receiver must be different."
                })

            _limit(
                sender_wallet,
                "TRANSFER",
                amount,
                "daily_transfer",
                "max_transfer",
            )

            existing = Transaction.objects.filter(
                reference=reference
            ).first()

            if existing:
                if existing.source_wallet_id == sender_wallet.id:
                    return existing, False

                raise ValidationError({
                    "detail": "Transaction reference already exists."
                })

            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT transfer_money(%s, %s, %s, %s)
                    """,
                    [
                        sender_wallet.id,
                        receiver.id,
                        amount,
                        reference,
                    ],
                )

                result = cursor.fetchone()[0]

                if result != "Transfer successful":
                    logger.warning(
                        "transfer_rejected user_id=%s result=%s",
                        sender.id,
                        result,
                    )

                    detail = (
                        "Insufficient balance."
                        if result == "Insufficient balance"
                        else "Transfer could not be completed."
                    )

                    raise ValidationError({
                        "detail": detail
                    })

            tx = Transaction.objects.get(
                reference=reference
            )

            if description:
                tx.description = description
                tx.save(update_fields=["description"])

            return tx, True

    except ValidationError:
        raise

    except Exception:
        logger.exception(
            "transfer_failed user_id=%s reference=%s",
            sender.id,
            reference,
        )

        raise ValidationError({
            "detail": "Transfer could not be completed."
        })