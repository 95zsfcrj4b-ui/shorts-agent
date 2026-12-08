"""Instagram Reels publishing via the official Instagram API with Instagram Login.

Token per account: secrets/instagram_<account>.json  (created by `main.py connect-instagram <account>`)
Flow: upload video to temporary storage -> create REELS container -> wait until processed -> publish.
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

from . import storage
from .config import ROOT, load_config
from .log import get_logger
from .retry import PermanentError, check_response, retry

log = get_logger(__name__)
SECRETS = ROOT / "secrets"
HOST = "https://graph.instagram.com"


def _base() -> str:
    ver = str((load_config().get("instagram_api_version") or "")).strip()
    return f"{HOST}/{ver}" if ver else HOST  # no version = your app's default version


def token_path(account: str) -> Path:
    return SECRETS / f"instagram_{account}.json"


def _load(account: str) -> dict:
    p = token_path(account)
    if not p.exists():
        raise PermanentError(f"Instagram account '{account}' isn't connected. Run: main.py connect-instagram {account}")
    return json.loads(p.read_text())


def _save(account: str, data: dict) -> None:
    SECRETS.mkdir(exist_ok=True)
    p = token_path(account)
    p.write_text(json.dumps(data, indent=2))
    os.chmod(p, 0o600)


@retry(attempts=3)
def _get(path: str, **params) -> dict:
    r = requests.get(f"{_base()}/{path}", params=params, timeout=60)
    return check_response(r, f"Instagram GET {path}").json()


def _post_once(path: str, **data) -> dict:
    r = requests.post(f"{_base()}/{path}", data=data, timeout=120)
    return check_response(r, f"Instagram POST {path}").json()


_post = retry(attempts=3)(_post_once)


def connect(account: str, token: str | None = None) -> str:
    token = (token or input("Paste the Instagram access token (from your Meta app dashboard): ")).strip()
    me = _get("me", fields="user_id,username,account_type", access_token=token)
    data = {"access_token": token, "user_id": str(me.get("user_id") or me.get("id")),
            "username": me.get("username"), "saved_at": datetime.now(timezone.utc).isoformat()}
    _save(account, data)
    try:
        refresh(account)  # turn a short-lived token into a long-lived one where possible
    except Exception as e:  # noqa: BLE001
        log.info("Token refresh skipped (%s) - fine if the token is already long-lived", e)
    print(f"Connected Instagram @{data['username']} ({me.get('account_type')}) as account '{account}'.")
    return data["username"]


def refresh(account: str) -> None:
    """Long-lived tokens last 60 days; refreshing weekly keeps them alive (needs token >24h old)."""
    data = _load(account)
    r = requests.get(f"{HOST}/refresh_access_token",
                     params={"grant_type": "ig_refresh_token", "access_token": data["access_token"]}, timeout=60)
    res = check_response(r, "Instagram token refresh").json()
    data["access_token"] = res["access_token"]
    data["expires_in"] = res.get("expires_in")
    data["saved_at"] = datetime.now(timezone.utc).isoformat()
    _save(account, data)
    log.info("Refreshed Instagram token for %s (valid %s days)", account, int(res.get("expires_in", 0)) // 86400)


def publish_reel(account: str, video: Path, cover: Path | None, caption: str, ai_label: bool = False) -> dict:
    """Returns {"id", "url"}."""
    acct = _load(account)
    token, uid = acct["access_token"], acct["user_id"]
    keys = []
    try:
        vkey, vurl = storage.put_temporary(video, "video/mp4")
        keys.append(vkey)
        params = {"media_type": "REELS", "video_url": vurl, "caption": caption[:2200],
                  "share_to_feed": "true", "access_token": token}
        if cover and cover.exists():
            ckey, curl = storage.put_temporary(cover, "image/jpeg")
            keys.append(ckey)
            params["cover_url"] = curl
        if ai_label:
            params["is_ai_generated"] = "true"
        try:
            container = _post(f"{uid}/media", **params)
        except PermanentError as e:
            if ai_label and "is_ai_generated" in str(e):
                log.warning("Instagram didn't accept the AI label field; posting without it")
                params.pop("is_ai_generated")
                container = _post(f"{uid}/media", **params)
            else:
                raise
        cid = container["id"]
        _wait_ready(cid, token)
        # no automatic retry here: a retry after a lost response could publish the Reel twice
        published = _post_once(f"{uid}/media_publish", creation_id=cid, access_token=token)
        media_id = published["id"]
        info = _get(media_id, fields="permalink", access_token=token)
        return {"id": media_id, "url": info.get("permalink", "")}
    finally:
        for k in keys:
            storage.delete(k)


def _wait_ready(container_id: str, token: str, timeout_s: int = 900) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        st = _get(container_id, fields="status_code,status", access_token=token)
        code = st.get("status_code")
        if code == "FINISHED":
            return
        if code in ("ERROR", "EXPIRED"):
            raise PermanentError(f"Instagram could not process the video: {st.get('status')}")
        time.sleep(15)
    raise RuntimeError("Instagram is still processing the video after 15 minutes")


def publishing_quota(account: str) -> dict:
    acct = _load(account)
    return _get(f"{acct['user_id']}/content_publishing_limit", fields="quota_usage,config",
                access_token=acct["access_token"])
