"""
JTech Tally Bridge - License middleware

Attaches the current license / tier information to every request
so views and templates can access it without re-querying.

Adds these attributes to each request:
    request.license            - License object or None
    request.tier               - current tier string
    request.is_free_tier       - bool
    request.is_paid_tier       - bool
    request.is_trial           - bool
"""

from core.licensing import get_active_license
from core.feature_flags import current_tier


class LicenseMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Attach license info to request
        request.license = get_active_license()
        request.tier = current_tier()
        request.is_free_tier = request.tier == "free"
        request.is_paid_tier = request.tier in ("pro", "business", "enterprise")
        request.is_trial = request.tier == "trial"
        return self.get_response(request)
