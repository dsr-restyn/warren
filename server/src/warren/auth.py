"""QR pairing and device token authentication."""

from __future__ import annotations

import io
import json
import secrets

import qrcode

from warren.db import Database


async def generate_pairing_token(db: Database, expires_seconds: int = 300) -> str:
    """Generate a one-time pairing token and store it."""
    token = secrets.token_hex(32)
    await db.store_pairing_token(token, expires_seconds=expires_seconds)
    return token


async def confirm_pairing(db: Database, pairing_token: str, device_name: str) -> dict | None:
    """Exchange a pairing token for a persistent device token."""
    if not await db.consume_pairing_token(pairing_token):
        return None
    device_token = secrets.token_hex(32)
    await db.store_device_token(device_token, device_name)
    return {"device_token": device_token}


def _qr_payload(server_url: str, pairing_token: str) -> str:
    """Build the JSON payload encoded in the QR code."""
    return json.dumps({"url": server_url, "token": pairing_token})


def generate_qr_png(server_url: str, pairing_token: str) -> bytes:
    """Generate a QR code PNG encoding the server URL and pairing token."""
    payload = _qr_payload(server_url, pairing_token)
    img = qrcode.make(payload)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def generate_voice_qr_png(server_host: str, port: int, device_token: str) -> bytes:
    """Generate R1 voice gateway pairing QR code.

    Encodes connection info in the format the R1 expects for
    OpenClaw-compatible gateway pairing.
    """
    payload = json.dumps(
        {
            "type": "clawdbot-gateway",
            "version": 1,
            "ips": [server_host],
            "port": port,
            "token": device_token,
            "protocol": "wss",
        }
    )
    img = qrcode.make(payload)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def generate_creation_qr_png(server_url: str, device_token: str) -> bytes:
    """Generate R1 Creation install QR code.

    Embeds a permanent device token in the creation URL query param.
    The R1 WebView clears localStorage between launches, so the token
    must be in the URL itself — no pairing exchange needed.
    """
    creation_url = f"{server_url}/creation/?token={device_token}"
    payload = json.dumps(
        {
            "title": "Warren",
            "url": creation_url,
            "description": "Claude Code from your R1",
            "iconUrl": "",
            "themeColor": "#7aa2f7",
        }
    )
    img = qrcode.make(payload)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()
