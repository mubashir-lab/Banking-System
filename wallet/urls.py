from django.urls import path
from . import views
urlpatterns = [
 path("", views.dashboard),
 path("api/auth/csrf/", views.csrf), path("api/auth/register/", views.register), path("api/auth/login/", views.login), path("api/auth/logout/", views.logout),
 path("api/profile/", views.profile), path("api/wallet/", views.wallet), path("api/wallet/deposit/", views.deposit), path("api/wallet/withdraw/", views.withdraw), path("api/transactions/", views.transactions), path("api/transactions/<int:pk>/", views.transaction_detail), path("api/transfers/", views.transfers), path("api/wallet/transfer/", views.transfers),
]
