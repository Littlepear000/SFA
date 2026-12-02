from __future__ import annotations

import atexit
import os
import threading
from typing import Dict, List, Optional, Tuple

import msal
from dotenv import dotenv_values

from config.config import ENV_FILE, MODEL


def build_endpoint(base_url: str, path: str) -> str:
    """Build the Responses API endpoint from BASE_URL."""
    base = base_url.rstrip("/")
    path = path if path.startswith("/") else f"/{path}"

    if base.endswith("/v1/responses"):
        return base[: -len("/responses")] + path

    if base.endswith("/v1"):
        return base + path

    return base + "/v1" + path


class AzureTokenManager:
    """
    Thread-safe Azure AD token manager.

    A token can be explicitly refreshed after a 401 response by calling
    get_token(force_refresh=True) or get_headers(force_refresh=True).
    """

    def __init__(
        self,
        app: msal.PublicClientApplication,
        api_key: str,
        scopes: List[str],
    ) -> None:
        self.app = app
        self.api_key = api_key
        self.scopes = scopes
        self._access_token: Optional[str] = None
        self._lock = threading.Lock()

    def _acquire_token(self, force_refresh: bool = False) -> str:
        accounts = self.app.get_accounts()
        result = None

        if accounts:
            result = self.app.acquire_token_silent(
                scopes=self.scopes,
                account=accounts[0],
                force_refresh=force_refresh,
            )

        if not result or "access_token" not in result:
            result = self.app.acquire_token_interactive(
                scopes=self.scopes
            )

        if "access_token" not in result:
            raise RuntimeError(
                f"Authentication failed: {result}"
            )

        self._access_token = str(result["access_token"])
        return self._access_token

    def get_token(self, force_refresh: bool = False) -> str:
        with self._lock:
            if self._access_token is None or force_refresh:
                return self._acquire_token(
                    force_refresh=force_refresh
                )

            return self._access_token

    def get_headers(
        self,
        force_refresh: bool = False,
    ) -> Dict[str, str]:
        token = self.get_token(
            force_refresh=force_refresh
        )

        return {
            "api-key": self.api_key,
            "Authorization": f"Bearer {token}",
            "Cache-Control": "no-cache",
            "Content-Type": "application/json",
        }


def make_api_session() -> Tuple[str, AzureTokenManager, str]:
    """
    Create the authenticated API session using the same .env convention
    and Azure AD authentication flow as the production DSA pipeline.
    """

    config = dotenv_values(ENV_FILE)

    required = [
        "API_KEY",
        "CLIENT_ID",
        "BASE_URL",  # the project .env name (the package originally read API_URL; same value)
        "TENANT_ID",
    ]

    missing = [
        key for key in required
        if not config.get(key)
    ]

    if missing:
        raise RuntimeError(
            f"Missing .env entries: {', '.join(missing)}"
        )

    authority = (
        f"https://login.microsoftonline.com/"
        f"{config['TENANT_ID']}"
    )

    scopes = [".default"]

    local_appdata = os.getenv("LOCALAPPDATA", "")

    if not local_appdata:
        raise RuntimeError(
            "LOCALAPPDATA environment variable is not set."
        )

    # Use the same persistent MSAL cache as the production pipeline.
    cache_file = os.path.join(
        local_appdata,
        ".IdentityService",
        "my_custom_cache.json",
    )

    os.makedirs(
        os.path.dirname(cache_file),
        exist_ok=True,
    )

    cache = msal.SerializableTokenCache()

    if os.path.exists(cache_file):
        with open(
            cache_file,
            "r",
            encoding="utf-8",
        ) as file:
            cache.deserialize(file.read())

    def save_cache() -> None:
        if cache.has_state_changed:
            with open(
                cache_file,
                "w",
                encoding="utf-8",
            ) as file:
                file.write(cache.serialize())

    atexit.register(save_cache)

    app = msal.PublicClientApplication(
        str(config["CLIENT_ID"]),
        authority=authority,
        token_cache=cache,
    )

    token_manager = AzureTokenManager(
        app=app,
        api_key=str(config["API_KEY"]),
        scopes=scopes,
    )

    # Authenticate before the batch begins.
    token_manager.get_token()

    responses_url = build_endpoint(
        str(config["BASE_URL"]),
        "/responses",
    )

    model = str(
        config.get("MODEL") or MODEL
    )

    return responses_url, token_manager, model
