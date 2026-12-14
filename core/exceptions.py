"""
JTech Tally Bridge - Licensing exceptions
"""


class LicenseError(Exception):
    """Base exception for all licensing-related errors."""


class LicenseNotFoundError(LicenseError):
    """No license has been activated on this installation."""


class LicenseInvalidError(LicenseError):
    """License signature is invalid or payload is tampered."""


class LicenseExpiredError(LicenseError):
    """License has expired beyond the grace period."""


class FeatureNotLicensedError(LicenseError):
    """
    Raised when a feature is accessed that is not available in the
    current tier.

    Attributes:
        feature: the feature codename that was denied
        required_tier: minimum tier needed for this feature
        current_tier: tier of the active license (or 'free')
    """

    def __init__(self, feature, required_tier, current_tier):
        self.feature = feature
        self.required_tier = required_tier
        self.current_tier = current_tier
        super().__init__(
            f"Feature '{feature}' requires tier '{required_tier}' "
            f"or higher. Current tier: '{current_tier}'. "
            f"Activate a license with: python main.py activate-license <path>"
        )


class TrialAlreadyUsedError(LicenseError):
    """A trial has already been started on this installation."""


class TrialExpiredError(LicenseError):
    """Trial period has ended."""
