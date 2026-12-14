"""
JTech Tally Bridge - Microsoft (Azure AD) OAuth SSO (real flow)

Implements the OAuth 2.0 Authorization Code flow against Microsoft
Identity Platform (Azure AD / Entra ID) for single sign-on.

ENVIRONMENT VARIABLES NEEDED:
- MICROSOFT_OAUTH_CLIENT_ID     : App (client) ID
- MICROSOFT_OAUTH_CLIENT_SECRET : App client secret
- MICROSOFT_TENANT_ID           : "common", "organizations", or a specific GUID
- MICROSOFT_REDIRECT_URI        : e.g. https://yourdomain.com/auth/microsoft/callback/

SETUP:
1. https://entra.microsoft.com  ->  App registrations > New registration
2. Note the Application (client) ID and Directory (tenant) ID
3. Certificates & secrets > New client secret, copy the value
4. API permissions: Microsoft Graph > Delegated > User.Read, email,
   profile, openid
5. Authentication > Add platform > Web > add redirect URI
6. Set env: MICROSOFT_OAUTH_CLIENT_ID, MICROSOFT_OAUTH_CLIENT_SECRET,
   MICROSOFT_TENANT_ID, MICROSOFT_REDIRECT_URI

Endpoints:
  - Authorize: https://login.microsoftonline.com/{tenant}/oauth2/v2.0/authorize
  - Token    : https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token
  - UserInfo : https://graph.microsoft.com/v1.0/me

Tier: Enterprise (sso_google_microsoft)
"""

import os
import urllib.parse
from typing import Dict, Optional

import requests

from config.logging_config import get_logger

log = get_logger(__name__)


class MicrosoftSSO:
    """
    Microsoft (Azure AD / Entra ID) OAuth SSO client.

    Usage:
        sso = MicrosoftSSO()
        if sso.configured:
            url = sso.get_login_url(state="csrf-token-here")
            # after Microsoft redirects back to your callback:
            user_info = sso.handle_callback(code)
    """

    AUTH_URL = "https://login.microsoftonline.com/{tenant}/oauth2/v2.0/authorize"
    TOKEN_URL = "https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token"
    GRAPH_ME_URL = "https://graph.microsoft.com/v1.0/me"

    SCOPES = ["User.Read", "email", "profile", "openid"]

    def __init__(self):
        self.client_id = os.environ.get("MICROSOFT_OAUTH_CLIENT_ID", "")
        self.client_secret = os.environ.get("MICROSOFT_OAUTH_CLIENT_SECRET", "")
        self.tenant_id = os.environ.get("MICROSOFT_TENANT_ID", "common") or "common"
        self.redirect_uri = os.environ.get(
            "MICROSOFT_REDIRECT_URI",
            "https://yourdomain.com/auth/microsoft/callback/",
        )

    # ------------------------------------------------------------------
    # Configuration
    # ------------------------------------------------------------------

    @property
    def configured(self) -> bool:
        return bool(
            self.client_id
            and self.client_secret
            and self.tenant_id
            and self.redirect_uri
        )

    def get_config_status(self) -> dict:
        return {
            "configured": self.configured,
            "has_client_id": bool(self.client_id),
            "has_client_secret": bool(self.client_secret),
            "has_tenant_id": bool(self.tenant_id),
            "has_redirect_uri": bool(self.redirect_uri),
            "tenant_id": self.tenant_id,
            "redirect_uri": self.redirect_uri,
            "scopes": list(self.SCOPES),
            "setup_instructions": (
                "1. https://entra.microsoft.com > App registrations > New registration  \n"
                "2. Note Application (client) ID and Directory (tenant) ID  \n"
                "3. Certificates & secrets > New client secret  \n"
                "4. API permissions: Microsoft Graph > Delegated > User.Read, email, profile, openid  \n"
                "5. Authentication > Web > add redirect URI  \n"
                "6. Set env: MICROSOFT_OAUTH_CLIENT_ID, MICROSOFT_OAUTH_CLIENT_SECRET, "
                "MICROSOFT_TENANT_ID, MICROSOFT_REDIRECT_URI"
            ),
        }

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _auth_url(self) -> str:
        return self.AUTH_URL.format(tenant=self.tenant_id)

    def _token_url(self) -> str:
        return self.TOKEN_URL.format(tenant=self.tenant_id)

    # ------------------------------------------------------------------
    # OAuth flow
    # ------------------------------------------------------------------

    def get_login_url(self, state: Optional[str] = None) -> str:
        """Build the Microsoft OAuth authorize URL (HTTP 302 target)."""

        if not self.configured:
            raise RuntimeError("Microsoft SSO not configured")

        params = {
            "client_id": self.client_id,
            "redirect_uri": self.redirect_uri,
            "response_type": "code",
            "response_mode": "query",
            "scope": " ".join(self.SCOPES),
            "prompt": "select_account",
        }
        if state:
            params["state"] = state
        return f"{self._auth_url()}?{urllib.parse.urlencode(params)}"

    def handle_callback(self, code: str) -> Dict:
        """
        Exchange the OAuth `code` for tokens and fetch user info from
        Microsoft Graph (/me).
        """

        if not self.configured:
            return {"error": "Microsoft SSO not configured"}
        if not code:
            return {"error": "Missing OAuth code"}

        body = {
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "code": code,
            "redirect_uri": self.redirect_uri,
            "grant_type": "authorization_code",
            "scope": " ".join(self.SCOPES),
        }
        try:
            r = requests.post(self._token_url(), data=body, timeout=30)
            if r.status_code != 200:
                return {
                    "error": "Token exchange failed",
                    "status": r.status_code,
                    "detail": r.text,
                }
            tokens = r.json()
        except requests.RequestException as exc:
            log.error("Microsoft token exchange failed: %s", exc)
            return {"error": str(exc)}

        access_token = tokens.get("access_token", "")
        user_info = {}
        if access_token:
            user_info = self.get_user_info(access_token)

        return {
            "access_token": access_token,
            "refresh_token": tokens.get("refresh_token"),
            "id_token": tokens.get("id_token"),
            "expires_in": tokens.get("expires_in"),
            "token_type": tokens.get("token_type", "Bearer"),
            "scope": tokens.get("scope", ""),
            "user": {
                "id": user_info.get("id"),
                "displayName": user_info.get("displayName"),
                "givenName": user_info.get("givenName"),
                "surname": user_info.get("surname"),
                "userPrincipalName": user_info.get("userPrincipalName"),
                "email": (
                    user_info.get("mail")
                    or user_info.get("userPrincipalName")
                    or ""
                ),
                "jobTitle": user_info.get("jobTitle"),
                "mobilePhone": user_info.get("mobilePhone"),
                "officeLocation": user_info.get("officeLocation"),
            },
        }

    def get_user_info(self, access_token: str) -> Dict:
        """GET https://graph.microsoft.com/v1.0/me"""

        if not access_token:
            return {}
        try:
            r = requests.get(
                self.GRAPH_ME_URL,
                headers={"Authorization": f"Bearer {access_token}"},
                timeout=15,
            )
            r.raise_for_status()
            return r.json()
        except requests.RequestException as exc:
            log.error("Microsoft get_user_info failed: %s", exc)
            return {}

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def map_to_django_user(self, user_info: Dict) -> Dict:
        """
        Map a Microsoft Graph user dict to a Django user lookup key.

        Looks up by email OR userPrincipalName.  Caller should call
        Django's get_or_create(User, **lookup, defaults=...) using this.
        """

        email = user_info.get("email") or ""
        upn = user_info.get("userPrincipalName", "")
        display_name = (user_info.get("displayName") or "").strip()
        first = user_info.get("givenName", "")
        last = user_info.get("surname", "")
        username = (email or upn).split("@")[0] if (email or upn) else display_name.replace(" ", "_").lower()

        lookup_field = "email" if email else "username"
        lookup_value = email or username

        return {
            "lookup_field": lookup_field,
            "lookup_value": lookup_value,
            "defaults": {
                "username": username,
                "first_name": first,
                "last_name": last,
                "email": email or upn,
            },
            "user_info": user_info,
        }


# ---------------------------------------------------------------------------
# Module-level helpers (back-compat with previous stub surface)
# ---------------------------------------------------------------------------

def is_configured() -> bool:
    return MicrosoftSSO().configured


def get_config_status() -> dict:
    return MicrosoftSSO().get_config_status()


def get_login_url(state: Optional[str] = None) -> str:
    """Return the Microsoft OAuth login URL. Raises if not configured."""

    return MicrosoftSSO().get_login_url(state=state)


def handle_callback(request=None) -> Dict:
    """
    Back-compat: extract `code` from a Django HttpRequest-like object
    or accept a dict, and run the OAuth exchange.
    """

    if request is None:
        return {"error": "Missing request"}
    code = None
    if isinstance(request, dict):
        code = request.get("code")
    elif hasattr(request, "GET"):
        code = request.GET.get("code")
    elif hasattr(request, "args"):
        code = request.args.get("code") if hasattr(request, "args") else None

    if not code:
        return {"error": "Missing OAuth code in callback"}
    return MicrosoftSSO().handle_callback(code)
