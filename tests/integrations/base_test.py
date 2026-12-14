"""
Base class for integration tests with mock HTTP responses.

Provides:
- ``MockResponse``            — mimics ``requests.Response``
- ``MockRequestsSession``     — intercepts all HTTP calls (requests.Session compatible)
- ``IntegrationTestCase``     — base ``unittest.TestCase`` with fixture helpers
- ``load_fixture()``          — load JSON fixture from ``tests/integrations/fixtures/``
- ``assert_called_once()``    — assert an API endpoint was hit exactly once
- ``assert_url_pattern()``    — assert the requested URL matches a regex

Design goals
------------
1. Zero network access — every integration test runs offline.
2. Fixtures live in ``tests/integrations/fixtures/*.json`` so a customer
   can read them, tweak them, and learn the shape of each vendor's API
   without registering for a sandbox account.
3. The mock layer mimics ``requests`` closely enough that the *real*
   client classes (``FlipkartClient``, ``ZohoCRMClient`` …) can be used
   unchanged — only the transport is swapped.
4. Error injection is first-class: pass ``status_code=500`` or
   ``malformed=True`` to simulate real-world API failures.

Usage
-----

.. code-block:: python

    from tests.integrations.base_test import (
        IntegrationTestCase, MockResponse,
    )

    class FlipkartTests(IntegrationTestCase):
        def test_list_orders_parses_orderitems(self):
            client = FlipkartClient()
            with self.mock_post(
                url="https://api.flipkart.net/sellers/v2/orders/search",
                fixture_file="flipkart_orders.json",
            ):
                orders = client.list_orders()
            self.assertEqual(len(orders), 2)
            self.assertEqual(orders[0]["orderId"], "OD123456789")

The mock context managers patch ``requests.post`` / ``requests.get``
*for the duration of the ``with`` block* — exactly like
``unittest.mock.patch`` but with sensible defaults for our 39
integrations.
"""

from __future__ import annotations

import json
import os
import re
import unittest
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from unittest.mock import MagicMock, patch

import requests as _requests

# ---------------------------------------------------------------------------
# Fixtures directory resolution
# ---------------------------------------------------------------------------

# tests/integrations/base_test.py -> tests/integrations/fixtures
_THIS_DIR = Path(__file__).resolve().parent
FIXTURES_DIR = _THIS_DIR / "fixtures"


def _fixture_path(filename: str) -> Path:
    """Return absolute path to ``tests/integrations/fixtures/<filename>``."""
    return FIXTURES_DIR / filename


def load_fixture(filename: str) -> Any:
    """Load a JSON fixture from ``tests/integrations/fixtures/``.

    Raises ``FileNotFoundError`` if the file does not exist and
    ``json.JSONDecodeError`` if the JSON is malformed — both are
    surfaced to the test author immediately rather than swallowed.
    """
    path = _fixture_path(filename)
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def list_fixtures() -> List[str]:
    """Return all fixture filenames (sorted). Useful for parametrized tests."""
    if not FIXTURES_DIR.exists():
        return []
    return sorted(p.name for p in FIXTURES_DIR.glob("*.json"))


# ---------------------------------------------------------------------------
# MockResponse — mimics requests.Response
# ---------------------------------------------------------------------------


class MockResponse:
    """A drop-in replacement for ``requests.Response``.

    Attributes:
        status_code: HTTP status (default 200)
        text:        response body as a string
        content:     response body as bytes
        headers:     response headers dict
        url:         the URL that was requested (for assertions)

    Methods:
        json():       returns the parsed JSON (or {} if not JSON)
        raise_for_status(): raises ``Exception`` if status >= 400
    """

    def __init__(
        self,
        json_data: Optional[Any] = None,
        status_code: int = 200,
        text: Optional[str] = None,
        content: Optional[bytes] = None,
        headers: Optional[Dict[str, str]] = None,
        url: str = "",
    ) -> None:
        self._json = json_data
        self.status_code = status_code
        self.url = url
        self.headers = headers or {"Content-Type": "application/json"}

        if text is not None:
            self.text = text
        elif json_data is not None:
            self.text = json.dumps(json_data)
        else:
            self.text = ""

        if content is not None:
            self.content = content
        else:
            self.content = self.text.encode("utf-8") if self.text else b""

        # ``requests`` exposes these; mimic for compatibility
        self.encoding = "utf-8"
        self.reason = "OK" if status_code < 400 else "Error"
        self.elapsed = 0.0
        self.cookies = {}

    # ---- core API --------------------------------------------------------

    def json(self) -> Any:
        """Return the parsed JSON payload, or ``{}`` if not JSON."""
        if self._json is not None:
            return self._json
        try:
            return json.loads(self.text or "")
        except (json.JSONDecodeError, ValueError):
            return {}

    def raise_for_status(self) -> None:
        """Mirror ``requests.Response.raise_for_status``.

        Raises ``requests.HTTPError`` (a subclass of
        ``requests.RequestException``) so the integration clients' existing
        ``except requests.RequestException`` handlers catch it exactly like
        a real failed call would.
        """
        if self.status_code >= 400:
            raise _requests.HTTPError(
                f"{self.status_code} {self.reason} Error: {self.text[:200]} "
                f"(url={self.url})"
            )

    # ---- conveniences ----------------------------------------------------

    @property
    def ok(self) -> bool:
        return self.status_code < 400

    def __repr__(self) -> str:  # pragma: no cover - debug only
        return f"<MockResponse status={self.status_code} url={self.url!r}>"


# ---------------------------------------------------------------------------
# MockRequestsSession — for clients that use requests.Session
# ---------------------------------------------------------------------------


class MockRequestsSession:
    """Mimics ``requests.Session`` for tests that need a session object.

    Each call to ``get`` / ``post`` looks up a registered handler by URL
    substring match. If no handler matches, a ``MockResponse(status=404)``
    is returned (mirrors a real unhandled route).

    Most tests don't need this — ``mock_get`` / ``mock_post`` on
    ``IntegrationTestCase`` patch the module-level ``requests.get`` /
    ``requests.post`` calls which is what the integration clients use.
    """

    def __init__(self) -> None:
        self._handlers: List[Tuple[str, str, Callable[..., MockResponse]]] = []
        self.calls: List[Dict[str, Any]] = []

    def register(
        self,
        method: str,
        url_substring: str,
        handler: Callable[..., MockResponse],
    ) -> None:
        self._handlers.append((method.upper(), url_substring, handler))

    def _dispatch(self, method: str, url: str, **kwargs) -> MockResponse:
        self.calls.append({"method": method.upper(), "url": url, "kwargs": kwargs})
        for h_method, h_url, handler in self._handlers:
            if h_method == method.upper() and h_url in url:
                return handler(url=url, **kwargs)
        return MockResponse(status_code=404, text="No mock registered", url=url)

    def get(self, url: str, **kwargs) -> MockResponse:
        return self._dispatch("GET", url, **kwargs)

    def post(self, url: str, **kwargs) -> MockResponse:
        return self._dispatch("POST", url, **kwargs)

    def request(self, method: str, url: str, **kwargs) -> MockResponse:
        return self._dispatch(method.upper(), url, **kwargs)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_response(
    fixture_file: Optional[str],
    status_code: int,
    json_data: Optional[Any],
    malformed: bool,
    url: str,
) -> MockResponse:
    """Build a ``MockResponse`` from either a fixture or inline JSON."""
    if malformed:
        return MockResponse(
            status_code=status_code,
            text="{ this is not valid json",
            url=url,
        )
    if fixture_file:
        data = load_fixture(fixture_file)
        return MockResponse(json_data=data, status_code=status_code, url=url)
    if json_data is not None:
        return MockResponse(json_data=json_data, status_code=status_code, url=url)
    # Empty 200 by default
    return MockResponse(status_code=status_code, url=url)


def _url_matches(actual_url: str, expected_url: str) -> bool:
    """Match by substring OR regex. Substring is the common case."""
    if expected_url.startswith("^") or expected_url.endswith("$"):
        return bool(re.search(expected_url, actual_url))
    return expected_url in actual_url


# ---------------------------------------------------------------------------
# IntegrationTestCase
# ---------------------------------------------------------------------------


class IntegrationTestCase(unittest.TestCase):
    """Base class for all integration tests.

    Subclasses get:
    - ``self.load_fixture(name)`` — load a JSON fixture
    - ``self.mock_get(url, fixture_file=...)`` — context manager that
      patches ``requests.get`` for a specific URL
    - ``self.mock_post(url, fixture_file=...)`` — same for ``requests.post``
    - ``self.assert_url_pattern(mock_calls, regex)`` — assert URL matches
    - ``self.assert_called_once(mock_calls)`` — assert exactly one call
    """

    fixture_dir: str = str(FIXTURES_DIR)

    # ---- fixtures --------------------------------------------------------

    def load_fixture(self, filename: str) -> Any:
        """Load a fixture from the standard fixtures directory."""
        return load_fixture(filename)

    # ---- mock helpers ----------------------------------------------------

    @contextmanager
    def mock_get(
        self,
        url: str,
        fixture_file: Optional[str] = None,
        status_code: int = 200,
        json_data: Optional[Any] = None,
        malformed: bool = False,
    ):
        """Patch ``requests.get`` so calls matching ``url`` return a fixture.

        Args:
            url: substring or regex (^...$) to match the request URL
            fixture_file: JSON fixture under tests/integrations/fixtures/
            status_code: HTTP status to return (default 200)
            json_data: inline JSON if you don't have a fixture file
            malformed: return invalid JSON text (for error-handling tests)
        """
        captured: List[Dict[str, Any]] = []

        def _fake_get(req_url, *args, **kwargs):
            captured.append({"url": req_url, "args": args, "kwargs": kwargs})
            if _url_matches(req_url, url):
                return _make_response(
                    fixture_file, status_code, json_data, malformed, req_url,
                )
            # Unmocked URL → 404 so tests fail loudly if a client hits
            # an endpoint we didn't intend.
            return MockResponse(status_code=404, text="Unmocked GET", url=req_url)

        with patch("requests.get", side_effect=_fake_get) as mock:
            mock.captured = captured  # type: ignore[attr-defined]
            yield mock

    @contextmanager
    def mock_post(
        self,
        url: str,
        fixture_file: Optional[str] = None,
        status_code: int = 200,
        json_data: Optional[Any] = None,
        malformed: bool = False,
    ):
        """Patch ``requests.post`` — see :meth:`mock_get`."""
        captured: List[Dict[str, Any]] = []

        def _fake_post(req_url, *args, **kwargs):
            captured.append({"url": req_url, "args": args, "kwargs": kwargs})
            if _url_matches(req_url, url):
                return _make_response(
                    fixture_file, status_code, json_data, malformed, req_url,
                )
            return MockResponse(status_code=404, text="Unmocked POST", url=req_url)

        with patch("requests.post", side_effect=_fake_post) as mock:
            mock.captured = captured  # type: ignore[attr-defined]
            yield mock

    @contextmanager
    def mock_request(
        self,
        url: str,
        method: str = "GET",
        fixture_file: Optional[str] = None,
        status_code: int = 200,
        json_data: Optional[Any] = None,
        malformed: bool = False,
    ):
        """Patch ``requests.request`` (used by some clients e.g. RazorpayBilling).

        ``method`` filters which HTTP verb gets the fixture; others fall
        through to 404.
        """
        captured: List[Dict[str, Any]] = []

        def _fake_request(m, req_url, *args, **kwargs):
            captured.append({"method": m, "url": req_url, "kwargs": kwargs})
            if m.upper() == method.upper() and _url_matches(req_url, url):
                return _make_response(
                    fixture_file, status_code, json_data, malformed, req_url,
                )
            return MockResponse(status_code=404, text="Unmocked request",
                                url=req_url)

        with patch("requests.request", side_effect=_fake_request) as mock:
            mock.captured = captured  # type: ignore[attr-defined]
            yield mock

    # ---- assertions ------------------------------------------------------

    def assert_url_pattern(self, mock_obj: MagicMock, pattern: str) -> None:
        """Assert that at least one call to ``mock_obj`` hit a URL matching ``pattern``."""
        calls = getattr(mock_obj, "captured", None) or list(mock_obj.call_args_list)
        for c in calls:
            url = c.get("url") if isinstance(c, dict) else (
                c[0][0] if c and c[0] else None
            )
            if url and _url_matches(url, pattern):
                return
        self.fail(f"No request URL matched pattern {pattern!r}. Calls: {calls}")

    def assert_called_once(self, mock_obj: MagicMock) -> None:
        """Assert exactly one HTTP call was made in the test."""
        captured = getattr(mock_obj, "captured", None)
        if captured is not None:
            self.assertEqual(len(captured), 1,
                             f"Expected 1 call, got {len(captured)}")
            return
        self.assertEqual(mock_obj.call_count, 1)

    def assert_not_called(self, mock_obj: MagicMock) -> None:
        """Assert the mock was never called."""
        captured = getattr(mock_obj, "captured", None)
        if captured is not None:
            self.assertEqual(len(captured), 0,
                             f"Expected 0 calls, got {len(captured)}")
            return
        self.assertEqual(mock_obj.call_count, 0)

    # ---- env helpers -----------------------------------------------------

    @contextmanager
    def env(self, **overrides: str):
        """Temporarily set environment variables for the duration of a block.

        Example::

            with self.env(FLIPKART_CLIENT_ID="x", FLIPKART_ACCESS_TOKEN="t"):
                client = FlipkartClient()
                assert client.configured
        """
        old_values = {k: os.environ.get(k) for k in overrides}
        try:
            for k, v in overrides.items():
                os.environ[k] = str(v)
            yield
        finally:
            for k, old in old_values.items():
                if old is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = old

    def clear_env(self, *keys: str) -> None:
        """Pop a set of environment variables (used to simulate unconfigured state)."""
        for k in keys:
            os.environ.pop(k, None)


# ---------------------------------------------------------------------------
# Module-level convenience
# ---------------------------------------------------------------------------


def fixture_path(filename: str) -> Path:
    """Public alias for ``_fixture_path`` — usable from outside the class."""
    return _fixture_path(filename)


__all__ = [
    "MockResponse",
    "MockRequestsSession",
    "IntegrationTestCase",
    "load_fixture",
    "list_fixtures",
    "fixture_path",
    "FIXTURES_DIR",
]
