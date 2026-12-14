"""
Integration test framework for JTech Tally Bridge.

This package provides:
- ``MockResponse``        — mimics ``requests.Response`` for offline testing
- ``MockRequestsSession`` — intercepts HTTP calls and replays fixtures
- ``IntegrationTestCase`` — base ``unittest.TestCase`` with fixture helpers

Importing this package has no side effects; individual test modules pull
in what they need from ``tests.integrations.base_test``.
"""
