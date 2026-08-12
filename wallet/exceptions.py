import logging
from django_ratelimit.exceptions import Ratelimited
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

logger = logging.getLogger("wallet")

def exception_handler(exc, context):
    if isinstance(exc, Ratelimited):
        logger.warning("rate_limit_triggered view=%s", getattr(context.get("view"), "__class__", type(None)).__name__)
        return Response({"detail": "Too many requests."}, status=429)
    logger.exception("drf_unhandled_exception view=%s exception_type=%s", getattr(context.get("view"), "__class__", type(None)).__name__, type(exc).__name__, exc_info=(type(exc), exc, exc.__traceback__))
    return drf_exception_handler(exc, context)
