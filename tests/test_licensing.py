"""Tests for the licensing system."""

import os
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

# Force a temp DB
os.environ.setdefault("DATABASE_PATH", "/tmp/jtech_unified.sqlite3")

import config.settings as settings_mod
settings_mod.DATABASE_PATH = Path("/tmp/jtech_unified.sqlite3")

from storage.database import reset_database
from storage.license_state import (
    store_license_payload, load_cached_license_payload,
    clear_license_payload, start_trial, get_trial_started_at,
    clear_trial, get_machine_fingerprint,
)
from core.exceptions import (
    LicenseInvalidError,
    LicenseExpiredError,
    TrialAlreadyUsedError,
    FeatureNotLicensedError,
)
from core.tier_config import (
    TIER_FEATURES, TIER_LIMITS, TIER_ORDER, tier_rank, tier_at_least,
    features_for_tier, minimum_tier_for_feature,
    TRIAL_DURATION_DAYS, LICENSE_DURATION_DAYS, LICENSE_GRACE_PERIOD_DAYS,
)
from scripts.issue_license import issue_license


class TestTierConfig(unittest.TestCase):

    def test_tier_order(self):
        self.assertEqual(tier_rank("free"), 0)
        self.assertEqual(tier_rank("trial"), 1)
        self.assertEqual(tier_rank("pro"), 2)
        self.assertEqual(tier_rank("business"), 3)
        self.assertEqual(tier_rank("enterprise"), 4)

    def test_tier_at_least(self):
        self.assertTrue(tier_at_least("enterprise", "free"))
        self.assertTrue(tier_at_least("pro", "pro"))
        self.assertFalse(tier_at_least("free", "pro"))
        self.assertFalse(tier_at_least("trial", "business"))

    def test_features_inheritance(self):
        # Each tier should include all features from tier below
        for i in range(len(TIER_ORDER) - 1):
            lower = TIER_FEATURES[TIER_ORDER[i]]
            higher = TIER_FEATURES[TIER_ORDER[i + 1]]
            self.assertTrue(lower.issubset(higher),
                f"{TIER_ORDER[i+1]} missing features from {TIER_ORDER[i]}")

    def test_minimum_tier_for_feature(self):
        # Free feature -> minimum tier = free
        self.assertEqual(minimum_tier_for_feature("report_trial_balance"), "free")
        # Pro feature -> minimum tier = trial (trial = Pro features)
        self.assertEqual(minimum_tier_for_feature("report_day_book"), "trial")
        # Business feature -> minimum tier = business
        self.assertEqual(minimum_tier_for_feature("report_gstr1"), "business")
        # Enterprise feature -> minimum tier = enterprise
        self.assertEqual(minimum_tier_for_feature("einvoice_generation"), "enterprise")

    def test_trial_features_subset_of_pro(self):
        # Trial features should be a subset of Pro features
        # (Pro may include additional features like full BRS)
        self.assertTrue(
            TIER_FEATURES["trial"].issubset(TIER_FEATURES["pro"]),
            "Pro tier should include all Trial features"
        )


class TestLicenseState(unittest.TestCase):

    def setUp(self):
        reset_database()

    def test_store_and_load_payload(self):
        payload = {"tier": "pro", "customer_name": "Test"}
        store_license_payload(payload)
        loaded = load_cached_license_payload()
        self.assertEqual(loaded["tier"], "pro")
        self.assertEqual(loaded["customer_name"], "Test")

    def test_clear_payload(self):
        store_license_payload({"tier": "pro"})
        clear_license_payload()
        self.assertIsNone(load_cached_license_payload())

    def test_machine_fingerprint_stable(self):
        fp1 = get_machine_fingerprint()
        fp2 = get_machine_fingerprint()
        self.assertEqual(fp1, fp2)
        self.assertEqual(len(fp1), 32)

    def test_start_trial_once(self):
        ts = start_trial()
        self.assertIsNotNone(ts)
        with self.assertRaises(TrialAlreadyUsedError):
            start_trial()

    def test_clear_trial_allows_restart(self):
        start_trial()
        clear_trial()
        # Should not raise
        start_trial()


class TestLicenseIssueAndVerify(unittest.TestCase):

    def setUp(self):
        reset_database()
        # Clear any cached license
        from core.licensing import reload_license
        reload_license()

    def _issue_test_license(self, tier="pro", duration_days=365):
        """Issue a license signed with test key."""

        return issue_license(
            customer_name="Test Customer",
            customer_email="test@example.com",
            tier=tier,
            duration_days=duration_days,
            use_test_key=True,
            output_dir=Path("/tmp/jtech_test_licenses"),
        )

    def test_issue_and_activate_pro_license(self):
        path = self._issue_test_license(tier="pro")
        self.assertTrue(path.exists())

        from core.licensing import activate_license, get_active_license, reload_license
        lic = activate_license(path)
        self.assertEqual(lic.tier, "pro")
        self.assertEqual(lic.customer_name, "Test Customer")
        self.assertFalse(lic.is_trial)
        self.assertGreater(lic.days_until_expiry(), 360)

        # Reload and verify it's cached
        reload_license()
        cached = get_active_license()
        self.assertIsNotNone(cached)
        self.assertEqual(cached.license_id, lic.license_id)

    def test_issue_business_license(self):
        path = self._issue_test_license(tier="business")
        from core.licensing import activate_license
        lic = activate_license(path)
        self.assertEqual(lic.tier, "business")

    def test_issue_enterprise_license(self):
        path = self._issue_test_license(tier="enterprise")
        from core.licensing import activate_license
        lic = activate_license(path)
        self.assertEqual(lic.tier, "enterprise")

    def test_tampered_payload_rejected(self):
        path = self._issue_test_license(tier="pro")
        # Tamper with the customer_name
        with open(path) as f:
            payload = json.load(f)
        payload["customer_name"] = "Hacked Customer"
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".lic", delete=False
        ) as tmp:
            json.dump(payload, tmp)
            tmp_path = tmp.name

        from core.licensing import load_license_from_file
        with self.assertRaises(LicenseInvalidError):
            load_license_from_file(tmp_path)

    def test_tampered_signature_rejected(self):
        path = self._issue_test_license(tier="pro")
        with open(path) as f:
            payload = json.load(f)
        # Flip a character in the signature
        sig = payload["signature"]
        payload["signature"] = sig[:-2] + ("AA" if sig[-2:] != "AA" else "BB")
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".lic", delete=False
        ) as tmp:
            json.dump(payload, tmp)
            tmp_path = tmp.name

        from core.licensing import load_license_from_file
        with self.assertRaises(LicenseInvalidError):
            load_license_from_file(tmp_path)

    def test_expired_license_raises(self):
        # Issue a license with negative duration (already expired)
        path = self._issue_test_license(duration_days=-10)
        from core.licensing import activate_license
        with self.assertRaises(LicenseExpiredError):
            activate_license(path)

    def test_deactivate_license(self):
        path = self._issue_test_license(tier="pro")
        from core.licensing import activate_license, deactivate_license, reload_license
        activate_license(path)
        deactivate_license()
        reload_license()

        # Should be free tier now
        from core.feature_flags import current_tier
        self.assertEqual(current_tier(), "free")


class TestFeatureFlags(unittest.TestCase):

    def setUp(self):
        reset_database()
        from core.licensing import reload_license, deactivate_license
        deactivate_license()
        reload_license()

    def test_free_tier_features(self):
        from core.feature_flags import is_enabled, current_tier
        self.assertEqual(current_tier(), "free")
        self.assertTrue(is_enabled("report_trial_balance"))
        self.assertTrue(is_enabled("masters_read"))
        self.assertFalse(is_enabled("report_gstr1"))
        self.assertFalse(is_enabled("einvoice_generation"))

    def test_pro_license_enables_pro_features(self):
        path = issue_license(
            customer_name="Test", customer_email="t@e.com",
            tier="pro", use_test_key=True,
            output_dir=Path("/tmp/jtech_test_licenses"),
        )
        from core.licensing import activate_license, reload_license
        activate_license(path)
        reload_license()

        from core.feature_flags import is_enabled, current_tier
        self.assertEqual(current_tier(), "pro")
        self.assertTrue(is_enabled("report_trial_balance"))   # free
        self.assertTrue(is_enabled("report_day_book"))         # pro
        self.assertFalse(is_enabled("report_gstr1"))           # business

    def test_business_license_enables_business_features(self):
        path = issue_license(
            customer_name="Test", customer_email="t@e.com",
            tier="business", use_test_key=True,
            output_dir=Path("/tmp/jtech_test_licenses"),
        )
        from core.licensing import activate_license, reload_license
        activate_license(path)
        reload_license()

        from core.feature_flags import is_enabled
        self.assertTrue(is_enabled("report_gstr1"))
        self.assertTrue(is_enabled("report_gstr3b"))
        self.assertFalse(is_enabled("einvoice_generation"))

    def test_check_feature_raises_when_not_licensed(self):
        from core.feature_flags import check_feature
        with self.assertRaises(FeatureNotLicensedError) as ctx:
            check_feature("report_gstr1")
        self.assertEqual(ctx.exception.feature, "report_gstr1")
        self.assertEqual(ctx.exception.required_tier, "business")
        self.assertEqual(ctx.exception.current_tier, "free")

    def test_requires_feature_decorator(self):
        from core.feature_flags import requires_feature

        @requires_feature("report_gstr1")
        def gated_function():
            return "success"

        with self.assertRaises(FeatureNotLicensedError):
            gated_function()


class TestTrialSystem(unittest.TestCase):

    def setUp(self):
        reset_database()
        from core.licensing import deactivate_license, reload_license
        deactivate_license()
        reload_license()

    def test_start_trial_grants_pro_features(self):
        from storage.license_state import start_trial
        from core.licensing import reload_license
        from core.feature_flags import current_tier, is_enabled

        start_trial()
        reload_license()

        self.assertEqual(current_tier(), "trial")
        # Trial = Pro features
        self.assertTrue(is_enabled("report_day_book"))
        self.assertTrue(is_enabled("report_aging"))
        self.assertFalse(is_enabled("report_gstr1"))

    def test_trial_cannot_be_restarted(self):
        from storage.license_state import start_trial
        start_trial()
        with self.assertRaises(TrialAlreadyUsedError):
            start_trial()

    def test_expired_trial_reverts_to_free(self):
        # Manually set trial_started_at to 15 days ago
        from storage.license_state import _set
        from datetime import datetime, timezone, timedelta
        old_ts = (datetime.now(timezone.utc) - timedelta(days=15)).isoformat()
        _set("trial_started_at", old_ts)

        from core.licensing import reload_license
        reload_license()

        from core.feature_flags import current_tier
        self.assertEqual(current_tier(), "free")


if __name__ == "__main__":
    unittest.main()
