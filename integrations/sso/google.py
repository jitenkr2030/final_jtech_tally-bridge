"""
JTech Tally Bridge - Google OAuth SSO (real flow)

Implements the OAuth 2.0 Authorization Code flow against Google's
identity platform to enable single sign-on for JTech users.

ENVIRONMENT VARIABLES NEEDED:
- GOOGLE_OAUTH_CLIENT_ID     : OAuth client ID
- GOOGLE_OAUTH_CLIENT_SECRET : OAuth client secret
- GOOGLE_OAUTH_REDIRECT_URI  : e.g. https://yourdomain.com/auth/google/callback/

SETUP:
1. https://console.cloud.google.com  ->  APIs & Services > Credentials
2. Configure OAuth consent screen (External or Internal)
3. Create OAuth client ID (Web application), add the redirect URI
4. Set env: GOOGLE_OAUTH_CLIENT_ID, GOOGLE_OAUTH_CLIENT_SECRET,
   GOOGLE_OAUTH_REDIRECT_URI

Endpoints:
  - Authorize: https://accounts.google.com/o/oauth2/v2/auth
  - Token    : https://oauth2.googleapis.com/token
  - UserInfo : https://www.googleapis.com/oauth2/v2/userinfo

Tier: Enterprise (sso_google_microsoft)
"""

import os
import base64
import json
import urllib.parse
from typing import Dict, Optional

import requests

from config.logging_config import get_logger

log = get_logger(__name__)


class GoogleSSO:
    """
    Google OAuth SSO client.

    Usage:
        sso = GoogleSSO()
        if sso.configured:
            url = sso.get_login_url(state="csrf-token-here")
            # after Google redirects back to your callback:
            user_info = sso.handle_callback(code)
    """

    AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
    TOKEN_URL = "https://oauth2.googleapis.com/token"
    USERINFO_URL = "https://www.googleapis.com/oauth2/v2/userinfo"

    SCOPES = ["openid", "email", "profile"]

    def __init__(self):
        self.client_id = os.environ.get("GOOGLE_OAUTH_CLIENT_ID", "")
        self.client_secret = os.environ.get("GOOGLE_OAUTH_CLIENT_SECRET", "")
        self.redirect_uri = os.environ.get(
            "GOOGLE_OAUTH_REDIRECT_URI",
            "https://yourdomain.com/auth/google/callback/",
        )

    # ------------------------------------------------------------------
    # Configuration
    # ------------------------------------------------------------------

    @property
    def configured(self) -> bool:
        return bool(
            self.client_id
            and self.client_secret
            and self.redirect_uri
        )

    def get_config_status(self) -> dict:
        return {
            "configured": self.configured,
            "has_client_id": bool(self.client_id),
            "has_client_secret": bool(self.client_secret),
            "has_redirect_uri": bool(self.redirect_uri),
            "redirect_uri": self.redirect_uri,
            "scopes": list(self.SCOPES),
            "setup_instructions": (
                "1. https://console.cloud.google.com > APIs & Services > Credentials  \n"
                "2. Configure OAuth consent screen  \n"
                "3. Create OAuth client ID (Web application), add redirect URI  \n"
                "4. Set env: GOOGLE_OAUTH_CLIENT_ID, GOOGLE_OAUTH_CLIENT_SECRET, "
                "GOOGLE_OAUTH_REDIRECT_URI"
            ),
        }

    # ------------------------------------------------------------------
    # OAuth flow
    # ------------------------------------------------------------------

    def get_login_url(self, state: Optional[str] = None) -> str:
        """Build the Google OAuth authorize URL (HTTP 302 target)."""

        if not self.configured:
            raise RuntimeError("Google SSO not configured")

        params = {
            "client_id": self.client_id,
            "redirect_uri": self.redirect_uri,
            "response_type": "code",
            "scope": " ".join(self.SCOPES),
            "access_type": "offline",
            "prompt": "consent",
            "include_granted_scopes": "true",
        }
        if state:
            params["state"] = state
        return f"{self.AUTH_URL}?{urllib.parse.urlencode(params)}"

    def handle_callback(self, code: str) -> Dict:
        """
        Exchange the OAuth `code` for tokens and decode the ID token.

        Returns a dict with: access_token, refresh_token, id_token,
        expires_in, token_type, and decoded user info (email, name,
        picture, sub).
        """

        if not self.configured:
            return {"error": "Google SSO not configured"}
        if not code:
            return {"error": "Missing OAuth code"}

        body = {
            "code": code,
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "redirect_uri": self.redirect_uri,
            "grant_type": "authorization_code",
        }
        try:
            r = requests.post(self.TOKEN_URL, data=body, timeout=30)
            if r.status_code != 200:
                return {"error": "Token exchange failed",
                        "status": r.status_code, "detail": r.text}
            tokens = r.json()
        except requests.RequestException as exc:
            log.error("Google token exchange failed: %s", exc)
            return {"error": str(exc)}

        # Decode the ID token (JWT) without verification - we trust HTTPS
        id_token = tokens.get("id_token", "")
        user_info_from_id = self._decode_id_token(id_token)

        # Optionally fetch fresh user info via the access token
        user_info_api = {}
        if tokens.get("access_token"):
            user_info_api = self.get_user_info(tokens["access_token"])

        user_info = {**user_info_from_id, **user_info_api}

        return {
            "access_token": tokens.get("access_token"),
            "refresh_token": tokens.get("refresh_token"),
            "id_token": id_token,
            "expires_in": tokens.get("expires_in"),
            "token_type": tokens.get("token_type", "Bearer"),
            "scope": tokens.get("scope", ""),
            "user": {
                "sub": user_info.get("sub"),
                "email": user_info.get("email"),
                "email_verified": user_info.get("email_verified"),
                "name": user_info.get("name"),
                "given_name": user_info.get("given_name"),
                "family_name": user_info.get("family_name"),
                "picture": user_info.get("picture"),
                "locale": user_info.get("locale"),
            },
        }

    def get_user_info(self, access_token: str) -> Dict:
        """GET https://www.googleapis.com/oauth2/v2/userinfo"""

        if not access_token:
            return {}
        try:
            r = requests.get(
                self.USERINFO_URL,
                headers={"Authorization": f"Bearer {access_token}"},
                timeout=15,
            )
            r.raise_for_status()
            return r.json()
        except requests.RequestException as exc:
            log.error("Google get_user_info failed: %s", exc)
            return {}

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _decode_id_token(self, id_token: str) -> Dict:
        """
        Decode (without signature verification) a Google ID token JWT.

        Returns the payload dict, or {} on failure.
        """

        if not id_token:
            return {}
        try:
            _, payload, _ = id_token.split(".")
            # JWT base64 is URL-safe, no padding
            padding = "=" * (-len(payload) % 4)
            decoded = base64.urlsafe_b64decode(payload + padding)
            return json.loads(decoded)
        except (ValueError, json.JSONDecodeError) as exc:
            log.warning("Google ID token decode failed: %s", exc)
            return {}

    def map_to_django_user(self, user_info: Dict) -> Dict:
        """
        Map a Google user-info dict to a Django user lookup key.

        Returns: {"lookup_field": "email", "lookup_value": "<email>",
                  "defaults": {"first_name", "last_name", "username"}}.
        Caller is expected to call Django's get_or_create(User, **lookup,
        defaults=...) using this dict.
        """

        email = user_info.get("email") or ""
        name = (user_info.get("name") or "").strip()
        first, last = user_info.get("given_name", ""), user_info.get("family_name", "")
        username = email.split("@")[0] if email else (name.replace(" ", "_").lower())

        return {
            "lookup_field": "email",
            "lookup_value": email,
            "defaults": {
                "username": username,
                "first_name": first,
                "last_name": last,
                "email": email,
            },
            "user_info": user_info,
        }


# ---------------------------------------------------------------------------
# Module-level helpers (back-compat with previous stub surface)
# ---------------------------------------------------------------------------

def is_configured() -> bool:
    return GoogleSSO().configured


def get_config_status() -> dict:
    return GoogleSSO().get_config_status()


def get_login_url(state: Optional[str] = None) -> str:
    """Return the Google OAuth login URL. Raises if not configured."""

    return GoogleSSO().get_login_url(state=state)


def handle_callback(request=None) -> Dict:
    """
    Back-compat: extract `code` from a Django HttpRequest-like object
    or accept a dict, and run the OAuth exchange.
    """

    code = None
    if request is None:
        return {"error": "Missing request"}
    if isinstance(request, dict):
        code = request.get("code")
    elif hasattr(request, "GET"):
        code = request.GET.get("code")
    elif hasattr(request, "args"):
        code = request.args.get("code") if hasattr(request, "args") else None

    if not code:
        return {"error": "Missing OAuth code in callback"}
    return GoogleSSO().handle_callback(code)
