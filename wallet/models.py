from django.db import models


class LegacyUser(models.Model):
    name = models.CharField(max_length=150)
    email = models.EmailField(unique=True)
    password = models.CharField(db_column="password_hash", max_length=256)
    status = models.CharField(max_length=20)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        managed = False
        db_table = "users"

    @property
    def is_authenticated(self): return True
    @property
    def is_active(self): return self.status.lower() == "active"


class Wallet(models.Model):
    user = models.ForeignKey(LegacyUser, db_column="user_id", on_delete=models.DO_NOTHING, related_name="wallets")
    balance = models.DecimalField(max_digits=18, decimal_places=2)
    currency = models.CharField(max_length=3)
    status = models.CharField(max_length=20)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()
    class Meta:
        managed = False
        db_table = "wallets"


class Transaction(models.Model):
    reference = models.CharField(max_length=64, unique=True)
    type = models.CharField(max_length=30)
    status = models.CharField(max_length=20)
    amount = models.DecimalField(max_digits=18, decimal_places=2)
    currency = models.CharField(max_length=3)
    source_wallet = models.ForeignKey(Wallet, db_column="source_wallet_id", on_delete=models.DO_NOTHING, related_name="sent_transactions", null=True, blank=True)
    destination_wallet = models.ForeignKey(Wallet, db_column="destination_wallet_id", on_delete=models.DO_NOTHING, related_name="received_transactions", null=True, blank=True)
    description = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()
    class Meta:
        managed = False
        db_table = "transactions"
