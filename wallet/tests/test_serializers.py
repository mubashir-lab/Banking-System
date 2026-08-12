from django.test import SimpleTestCase
from wallet.serializers import TransferSerializer

class TransferInputTests(SimpleTestCase):
    def test_rejects_non_positive_amount(self):
        s = TransferSerializer(data={"receiver":"person@example.test", "amount":"0", "reference":"TXN-1"})
        self.assertFalse(s.is_valid())
    def test_rejects_malformed_reference(self):
        s = TransferSerializer(data={"receiver":"person@example.test", "amount":"1.00", "reference":"bad reference"})
        self.assertFalse(s.is_valid())
