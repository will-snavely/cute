"""Signing in to Google, for fetching media from Drive.

Needs the optional extra: ``pip install 'cutey[drive]'``.

Google requires an OAuth client to sign in with. Make one in your own
Google Cloud project (an "OAuth client ID" of type "Desktop app", with the
Drive API enabled), download its JSON, and either put it at
``~/.config/cutey/google-client.json``, set ``CUTEY_GOOGLE_CLIENT_SECRETS``
to its path, or pass ``--client-secrets`` to ``cutey drive login``.

Access is read-only. The token is stored at ``~/.config/cutey/google-token.json``.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path

from cutey.drive import DriveError, NotSignedIn

SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]


def config_dir() -> Path:
    if env := os.environ.get("CUTEY_CONFIG_DIR"):
        return Path(env)
    base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / "cutey"


def client_secrets_path() -> Path:
    if env := os.environ.get("CUTEY_GOOGLE_CLIENT_SECRETS"):
        return Path(env)
    return config_dir() / "google-client.json"


def token_path() -> Path:
    return config_dir() / "google-token.json"


def _need_libraries():
    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError:
        raise DriveError(
            "Google Drive support isn't installed; run: pip install 'cutey[drive]'"
        ) from None
    return Request, Credentials, InstalledAppFlow


def login(client_secrets: str | Path | None = None) -> str:
    """Sign in through the browser and save the token. Returns where it was saved."""
    _, _, InstalledAppFlow = _need_libraries()
    secrets = Path(client_secrets) if client_secrets else client_secrets_path()
    if not secrets.is_file():
        raise DriveError(
            f"no Google OAuth client file at {secrets}. Make a 'Desktop app' OAuth client in "
            "Google Cloud (with the Drive API enabled), download its JSON, and pass it with "
            "--client-secrets or save it there."
        )
    flow = InstalledAppFlow.from_client_secrets_file(str(secrets), SCOPES)
    credentials = flow.run_local_server(port=0, open_browser=True)
    _save(credentials.to_json())
    return str(token_path())


def logout() -> bool:
    """Forget the saved token. True if there was one."""
    path = token_path()
    if path.exists():
        path.unlink()
        return True
    return False


def _save(token_json: str) -> None:
    path = token_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch(mode=0o600, exist_ok=True)
    path.chmod(0o600)
    path.write_text(token_json, encoding="utf-8")


def token_provider() -> Callable[[], str]:
    """A function returning a fresh access token, refreshing it as needed."""
    TransportRequest, Credentials, _ = _need_libraries()
    path = token_path()
    if not path.is_file():
        raise NotSignedIn("not signed in to Google Drive; run: cutey drive login")
    credentials = Credentials.from_authorized_user_file(str(path), SCOPES)

    def token() -> str:
        if not credentials.valid:
            if not credentials.refresh_token:
                raise NotSignedIn("Google sign-in has expired; run: cutey drive login")
            try:
                credentials.refresh(TransportRequest())
            except Exception as e:  # google.auth.exceptions.RefreshError and transport errors
                raise NotSignedIn(f"couldn't refresh Google sign-in ({e}); run: cutey drive login") from None
            _save(credentials.to_json())
        return credentials.token

    return token
