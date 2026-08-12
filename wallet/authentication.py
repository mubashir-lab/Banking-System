from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed
from .models import LegacyUser

class WalletSessionAuthentication(BaseAuthentication):
    def authenticate(self, request):
        user_id = request.session.get("wallet_user_id")
        if not user_id:
            return None
        try:
            user = LegacyUser.objects.get(pk=user_id)
        except LegacyUser.DoesNotExist:
            request.session.flush()
            raise AuthenticationFailed("Authentication required.")
        if not user.is_active:
            request.session.flush()
            raise AuthenticationFailed("Account is unavailable.")
        return user, None
