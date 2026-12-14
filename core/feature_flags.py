"""
JTech Tally Bridge - Feature flag system

Provides decorators and utility functions for checking whether a
feature is enabled for the current tier.

Usage:

    from core.feature_flags import requires_feature, requires_tier

    @requires_feature("report_gstr1")
    def generate_gstr1():
        ...

    @requires_tier("pro")
    def read_vouchers_unlimited():
        ...

    from core.feature_flags import is_enabled
    if is_enabled("excel_export_all"):
        ...
"""

import functools

from config.logging_config import get_logger
from core.exceptions import FeatureNotLicensedError
from core.licensing import get_current_tier, get_current_features
from core.tier_config import (
    tier_rank,
    tier_at_least,
    minimum_tier_for_feature,
)

log = get_logger(__name__)


def is_enabled(feature: str) -> bool:
    """Return True if the given feature is enabled for the current tier."""

    return feature in get_current_features()


def current_tier() -> str:
    """Public accessor for the current tier name."""

    return get_current_tier()


def check_feature(feature: str):
    """
    Raise FeatureNotLicensedError if the feature is not enabled.

    Returns True if enabled (useful for inline checks).
    """

    if is_enabled(feature):
        return True

    required = minimum_tier_for_feature(feature)
    current = current_tier()
    log.info(
        "Feature denied: %s required_tier=%s current_tier=%s",
        feature, required, current,
    )
    raise FeatureNotLicensedError(
        feature=feature,
        required_tier=required,
        current_tier=current,
    )


def check_tier(required_tier: str):
    """Raise FeatureNotLicensedError if current tier is below required."""

    current = current_tier()
    if tier_at_least(current, required_tier):
        return True

    # Pick a representative feature for the message
    raise FeatureNotLicensedError(
        feature=f"tier_{required_tier}",
        required_tier=required_tier,
        current_tier=current,
    )


def requires_feature(feature: str):
    """Decorator: raise if the feature is not enabled."""

    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            check_feature(feature)
            return func(*args, **kwargs)
        wrapper.__required_feature__ = feature
        return wrapper
    return decorator


def requires_tier(required_tier: str):
    """Decorator: raise if current tier is below required."""

    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            check_tier(required_tier)
            return func(*args, **kwargs)
        wrapper.__required_tier__ = required_tier
        return wrapper
    return decorator


# ----------------------------------------------------------------------------
# Numerical limit helpers
# ----------------------------------------------------------------------------

def get_max_companies():
    """Max companies allowed for current tier, or None for unlimited."""

    from core.tier_config import get_limit
    return get_limit(current_tier(), "max_companies")


def get_max_users():
    from core.tier_config import get_limit
    return get_limit(current_tier(), "max_users")


def get_voucher_history_days():
    """
    Days of voucher history allowed for current tier.
    None = unlimited.
    """

    from core.tier_config import get_limit
    return get_limit(current_tier(), "voucher_history_days")


def get_max_sync_runs_per_day():
    from core.tier_config import get_limit
    return get_limit(current_tier(), "max_sync_runs_per_day")
