from decimal import Decimal
from rest_framework import serializers
from .models import Transaction, Wallet

class WalletSerializer(serializers.ModelSerializer):
    class Meta:
        model = Wallet
        fields = ("id", "balance", "currency", "status", "created_at", "updated_at")
        read_only_fields = fields

class TransactionSerializer(serializers.ModelSerializer):
    source = serializers.SerializerMethodField()
    destination = serializers.SerializerMethodField()
    def get_source(self, obj): return obj.source_wallet_id
    def get_destination(self, obj): return obj.destination_wallet_id
    class Meta:
        model = Transaction
        fields = ("id", "reference", "type", "status", "amount", "currency", "source", "destination", "description", "created_at", "updated_at")
        read_only_fields = fields

class TransferSerializer(serializers.Serializer):
    receiver = serializers.EmailField(max_length=254)
    amount = serializers.IntegerField(min_value=1, max_value=2147483647)
    reference = serializers.RegexField(r"^[A-Za-z0-9][A-Za-z0-9_-]{2,63}$", max_length=64, required=False)
    description = serializers.CharField(max_length=500, required=False, allow_blank=True)

class MoneySerializer(serializers.Serializer):
    amount = serializers.IntegerField(min_value=1, max_value=2147483647)
    description = serializers.CharField(max_length=500, required=False, allow_blank=True)
