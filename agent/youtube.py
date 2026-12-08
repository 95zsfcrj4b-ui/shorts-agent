"""YouTube Data API v3: OAuth connection per account + resumable Shorts upload.

Credentials: secrets/google_client_secret.json (OAuth "Desktop app" client from Google Cloud)
Tokens:      secrets/youtube_<account>.json (created by `main.py connect-youtube <account>`)
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from .config import ROOT
from .log import get_logger
from .retry import PermanentError

log = get_logger(__name__)

SECRETS = ROOT / "secrets"
CLIENT_SECRET = SECRETS / "google_client_secret.json"
# upload now; read-only + analytics are requested up front so Phase 4 needs no re-login
SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]
REDIRECT = "http://localhost:8080/"


def token_path(account: str) -> Path:
    return SECRETS / f"youtube_{account}.json"


def connect(account: str) -> str:
    """Interactive one-time login. Works on a server without a browser (copy/paste the final URL)."""
    from google_auth_oauthlib.flow import Flow

    if not CLIENT_SECRET.exists():
        raise PermanentError(f"Put your OAuth client file at {CLIENT_SECRET} first (docs/PHASE3_SETUP.md, step A4).")
    os.environ.setdefault("OAUTHLIB_INSECURE_TRANSPORT", "1")  # redirect is to localhost only
    flow = Flow.from_client_secrets_file(str(CLIENT_SECRET), scopes=SCOPES, redirect_uri=REDIRECT)
    url, _ = flow.authorization_url(access_type="offline", prompt="consent", include_granted_scopes="true")
    print("\n1) Open this link on your computer or phone, sign in, and PICK THE RIGHT CHANNEL for "
          f"'{account}':\n\n{url}\n")
    print("2) After you click Allow, the browser goes to a page that fails to load (starts with "
          "http://localhost:8080). That's expected.\n   Copy the WHOLE address from the address bar and paste it here.\n")
    response = input("Paste the address here: ").strip()
    flow.fetch_token(authorization_response=response)
    SECRETS.mkdir(exist_ok=True)
    path = token_path(account)
    path.write_text(flow.credentials.to_json())
    os.chmod(path, 0o600)
    title = channel_title(account)
    print(f"\nConnected YouTube channel '{title}' as account '{account}'.")
    return title


def _credentials(account: str):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    path = token_path(account)
    if not path.exists():
        raise PermanentError(f"YouTube account '{account}' isn't connected. Run: main.py connect-youtube {account}")
    creds = Credentials.from_authorized_user_file(str(path), SCOPES)
    if not creds.valid:
        if creds.refresh_token:
            try:
                creds.refresh(Request())
            except Exception as e:  # noqa: BLE001
                raise PermanentError(f"YouTube login for '{account}' expired or was revoked ({e}). "
                                     f"Run: main.py connect-youtube {account}") from e
            path.write_text(creds.to_json())
        else:
            raise PermanentError(f"YouTube login for '{account}' has no refresh token. Reconnect it.")
    return creds


def client(account: str, api: str = "youtube", version: str = "v3"):
    from googleapiclient.discovery import build
    return build(api, version, credentials=_credentials(account), cache_discovery=False)


def channel_title(account: str) -> str:
    res = client(account).channels().list(part="snippet", mine=True).execute()
    items = res.get("items", [])
    return items[0]["snippet"]["title"] if items else "(no channel found on this Google account)"


def upload(account: str, video: Path, meta: dict, privacy: str = "public") -> dict:
    """Upload a Short. Returns {"id", "url", "privacy"}. Raises PermanentError on non-retryable problems."""
    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload

    yt = meta["youtube"]
    body = {
        "snippet": {
            "title": yt["title"][:100],
            "description": yt["description"][:5000],
            "tags": yt.get("tags", [])[:30],
            "categoryId": yt.get("category_id", "22"),
            "defaultLanguage": "en",
            "defaultAudioLanguage": "en",
        },
        "status": {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": bool(yt.get("made_for_kids", False)),
            "containsSyntheticMedia": bool(yt.get("contains_synthetic_media", False)),
        },
    }
    parts = ["snippet", "status"]
    if yt.get("paid_promotion"):
        body["paidProductPlacementDetails"] = {"hasPaidProductPlacement": True}
        parts.append("paidProductPlacementDetails")

    def _insert(body, parts):
        media = MediaFileUpload(str(video), mimetype="video/mp4", chunksize=8 * 1024 * 1024, resumable=True)
        req = client(account).videos().insert(part=",".join(parts), body=body, media_body=media)
        response, failures = None, 0
        while response is None:
            try:
                _status, response = req.next_chunk()
            except HttpError as e:
                if e.resp.status in (500, 502, 503, 504) and failures < 5:
                    failures += 1
                    time.sleep(2 ** failures)
                    continue
                raise
        return response

    try:
        response = _insert(body, parts)
    except HttpError as e:
        text = e.content.decode(errors="ignore") if isinstance(e.content, bytes) else str(e)
        if "paidProductPlacement" in text and "paidProductPlacementDetails" in parts:
            log.warning("YouTube rejected the paid-promotion field; uploading without it")
            body.pop("paidProductPlacementDetails")
            parts.remove("paidProductPlacementDetails")
            response = _insert(body, parts)
            response["_note"] = "Tick 'paid promotion' manually in YouTube Studio for this video."
        elif e.resp.status in (400, 401, 403):
            reason = _reason(text)
            if reason in ("quotaExceeded", "uploadLimitExceeded", "rateLimitExceeded"):
                raise RuntimeError(f"YouTube {reason}; will retry at the next posting slot") from e
            raise PermanentError(f"YouTube upload refused ({reason}): {text[:300]}") from e
        else:
            raise
    vid = response["id"]
    actual = response.get("status", {}).get("privacyStatus", privacy)
    return {"id": vid, "url": f"https://youtube.com/shorts/{vid}", "privacy": actual,
            "note": response.get("_note", "")}


def _reason(text: str) -> str:
    try:
        return json.loads(text)["error"]["errors"][0]["reason"]
    except Exception:  # noqa: BLE001
        return "unknown"
