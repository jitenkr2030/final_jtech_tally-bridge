"""
JTech Tally Bridge - Sentry error monitoring integration

Wraps the Sentry Python SDK so the bridge can centrally capture
exceptions, breadcrumbs, and per-request user/tag context.

ENVIRONMENT VARIABLES NEEDED:
- SENTRY_DSN              : DSN from https://sentry.io (or self-hosted)
- SENTRY_ENVIRONMENT      : default "production" (dev/staging/prod)
- SENTRY_TRACES_SAMPLE_RATE : default 0.1 (performance sampling)

SETUP:
1. https://sentry.io  ->  create project (Python)
2. Copy the DSN from project settings
3. pip install sentry-sdk
4. Set env: SENTRY_DSN, (optional) SENTRY_ENVIRONMENT, SENTRY_TRACES_SAMPLE_RATE

Tier: Enterprise (sentry_monitoring)
"""

import os
import subprocess
import sys
from typing import Optional

from config.logging_config import get_logger

log = get_logger(__name__)


class SentrySetup:
    """
    Sentry SDK setup + helper facade.

    Usage:
        s = SentrySetup()
        if s.configured:
            s.initialize()
            ...
            try:
                risky_call()
            except Exception as exc:
                s.capture_exception(exc)
    """

    def __init__(self):
        self.dsn = os.environ.get("SENTRY_DSN", "")
        self.environment = os.environ.get("SENTRY_ENVIRONMENT", "production") or "production"
        try:
            self.traces_sample_rate = float(
                os.environ.get("SENTRY_TRACES_SAMPLE_RATE", "0.1") or "0.1"
            )
        except ValueError:
            self.traces_sample_rate = 0.1
        self._initialized = False

    # ------------------------------------------------------------------
    # Configuration
    # ------------------------------------------------------------------

    @property
    def configured(self) -> bool:
        return bool(self.dsn)

    def get_config_status(self) -> dict:
        return {
            "configured": self.configured,
            "has_dsn": bool(self.dsn),
            "environment": self.environment,
            "traces_sample_rate": self.traces_sample_rate,
            "sdk_installed": self._sdk_installed(),
            "setup_instructions": (
                "1. https://sentry.io > create project (Python)  \n"
                "2. Copy the DSN from project settings  \n"
                "3. pip install sentry-sdk  \n"
                "4. Set env: SENTRY_DSN, (optional) SENTRY_ENVIRONMENT, "
                "SENTRY_TRACES_SAMPLE_RATE"
            ),
        }

    # ------------------------------------------------------------------
    # SDK lifecycle
    # ------------------------------------------------------------------

    @staticmethod
    def _sdk_installed() -> bool:
        try:
            import sentry_sdk  # noqa: F401
            return True
        except ImportError:
            return False

    def install_dsn(self) -> dict:
        """pip install sentry-sdk in the current interpreter."""

        try:
            result = subprocess.run(
                [sys.executable, "-m", "pip", "install", "sentry-sdk"],
                capture_output=True,
                text=True,
                timeout=120,
                check=False,
            )
            installed = result.returncode == 0
            return {
                "success": installed,
                "returncode": result.returncode,
                "stdout": result.stdout[-1000:] if result.stdout else "",
                "stderr": result.stderr[-1000:] if result.stderr else "",
                "sdk_installed": self._sdk_installed(),
            }
        except Exception as exc:
            log.error("Sentry SDK install failed: %s", exc)
            return {"success": False, "error": str(exc)}

    def initialize(self) -> bool:
        """
        Initialize the Sentry SDK with the configured DSN, environment,
        and traces_sample_rate.  Safe to call multiple times.
        """

        if not self.configured:
            log.info("Sentry DSN not set, skipping init")
            return False

        if self._initialized:
            return True

        if not self._sdk_installed():
            log.warning("sentry-sdk not installed - call install_dsn() first")
            return False

        try:
            import sentry_sdk
            sentry_sdk.init(
                dsn=self.dsn,
                environment=self.environment,
                traces_sample_rate=self.traces_sample_rate,
                send_default_pii=False,
            )
            self._initialized = True
            log.info(
                "Sentry initialized: env=%s traces_sample_rate=%.2f",
                self.environment, self.traces_sample_rate,
            )
            return True
        except Exception as exc:
            log.error("Sentry initialize failed: %s", exc)
            return False

    # ------------------------------------------------------------------
    # Capture helpers
    # ------------------------------------------------------------------

    def capture_exception(self, exc: BaseException) -> Optional[str]:
        """Capture an exception; returns the Sentry event_id if available."""

        if not self._initialized:
            self.initialize()
        if not self._initialized:
            return None
        try:
            import sentry_sdk
            return sentry_sdk.capture_exception(exc)
        except Exception as exc_inner:
            log.error("capture_exception failed: %s", exc_inner)
            return None

    def capture_message(self, msg: str, level: str = "info") -> Optional[str]:
        """Capture a free-form message at the given level."""

        if not self._initialized:
            self.initialize()
        if not self._initialized:
            return None
        try:
            import sentry_sdk
            return sentry_sdk.capture_message(msg, level=level)
        except Exception as exc:
            log.error("capture_message failed: %s", exc)
            return None

    def set_user(self, user_dict: dict) -> bool:
        """Associate the current Sentry scope with a user dict."""

        if not self._initialized:
            self.initialize()
        if not self._initialized:
            return False
        try:
            import sentry_sdk
            sentry_sdk.set_user(user_dict)
            return True
        except Exception as exc:
            log.error("set_user failed: %s", exc)
            return False

    def set_tag(self, key: str, value: str) -> bool:
        """Set a tag on the current Sentry scope."""

        if not self._initialized:
            self.initialize()
        if not self._initialized:
            return False
        try:
            import sentry_sdk
            sentry_sdk.set_tag(key, value)
            return True
        except Exception as exc:
            log.error("set_tag failed: %s", exc)
            return False

    def test_error(self) -> None:
        """Raise a RuntimeError to verify Sentry capture is working."""

        raise RuntimeError("Sentry test from JTech")


# ---------------------------------------------------------------------------
# Module-level helpers (back-compat with previous stub surface)
# ---------------------------------------------------------------------------

def is_configured() -> bool:
    return SentrySetup().configured


def get_config_status() -> dict:
    return SentrySetup().get_config_status()


def init_sentry() -> bool:
    """Initialize Sentry SDK if DSN is configured."""

    return SentrySetup().initialize()
