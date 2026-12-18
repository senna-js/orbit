"""Public pre-login response contracts for this installation."""
import json
import os
from urllib.parse import urlsplit
import httpx
from .core import POSTGRES, ORIGIN, fail


def ui_version():
    return os.getenv("DECK_UI_VERSION") or "0.3.3"


def health():
    # Render polls this liveness route. Avoid opening a new DB connection on each poll.
    return dict(ok=True, app="Deck API", version=ui_version(),
                db="postgresql" if POSTGRES else "sqlite")


def auth_config():
    site = os.getenv("TURNSTILE_SITE_KEY", "").strip()
    secret = os.getenv("TURNSTILE_SECRET_KEY", "").strip()
    if bool(site) != bool(secret):
        fail("konfigurasi_turnstile_tidak_lengkap", 503)
    return dict(turnstile_site_key=site, turnstile_active=bool(site), password_reset=True)


async def validate_challenge(body, mime):
    if not auth_config()["turnstile_active"]:
        return
    if len(body) > 1048576:
        fail("json_terlalu_besar", 413)
    if mime != "application/json":
        fail("gunakan_json", 415)
    data = json.loads(body)
    token = data.get("turnstile_token") if isinstance(data, dict) else None
    if not isinstance(token, str) or not token.strip() or len(token) > 2048:
        fail("verifikasi_diperlukan", 403)
    try:
        async with httpx.AsyncClient(timeout=6, trust_env=False) as client:
            result = await client.post(
                "https://challenges.cloudflare.com/turnstile/v0/siteverify",
                data={"secret": os.environ["TURNSTILE_SECRET_KEY"].strip(), "response":token},
            )
            result.raise_for_status()
            verdict = result.json()
    except (httpx.HTTPError, ValueError):
        fail("verifikasi_tidak_tersedia", 503)
    if (not isinstance(verdict, dict) or verdict.get("success") is not True
            or not urlsplit(ORIGIN).hostname
            or verdict.get("hostname") != urlsplit(ORIGIN).hostname):
        fail("verifikasi_gagal", 403)
