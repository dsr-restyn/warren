"""Entry point: python -m warren"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import secrets
import socket

import qrcode
import uvicorn

from warren.config import Settings
from warren.db import Database

logger = logging.getLogger(__name__)


def get_local_ip() -> str:
    """Detect the primary local network IP address of the host machine."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        # Does not need to be reachable, just triggers routing selection
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
    except Exception:
        ip = "127.0.0.1"
    finally:
        s.close()
    return ip


def print_startup_qr_codes(settings: Settings) -> str:
    """Pre-register device token and print ASCII QR codes for the R1."""
    local_ip = get_local_ip()
    server_url = f"http://{local_ip}:{settings.port}"
    # Generate a fresh, unguessable pairing token each startup. Set
    # WARREN_LOCAL_TOKEN to keep a stable token across restarts during dev.
    token = os.environ.get("WARREN_LOCAL_TOKEN") or secrets.token_urlsafe(24)

    # Register the pairing token in the database
    async def save_token():
        db = Database(settings.db)
        await db.initialize()
        await db.store_device_token(token, "Local Rabbit R1")
        await db.close()

    try:
        asyncio.run(save_token())
    except Exception as e:
        logger.warning("Database startup token setup failed: %s", e)

    print("\n" + "─" * 60)
    print("Warren server started")
    print(f"  Local host IP:   {local_ip}")
    print(f"  Backend adapter: {settings.backend.upper()}")
    print(f"  Database path:   {settings.db}")
    print("─" * 60)

    # 1. R1 Creation / WebView QR Code
    creation_url = f"{server_url}/creation/?token={token}"
    creation_payload = json.dumps(
        {
            "title": f"Warren ({settings.backend.upper()})",
            "url": creation_url,
            "description": "Warren general proxy from R1",
            "iconUrl": "",
            "themeColor": "#7aa2f7",
        }
    )

    print("\nPair R1 WebView / Creation UI")
    print("Scan this QR code with your Rabbit R1 to open the Warren WebView:")
    qr1 = qrcode.QRCode()
    qr1.add_data(creation_payload)
    qr1.print_ascii(invert=True)
    print(f"Direct URL: {creation_url}")

    # 2. Voice PTT Pairing QR Code (if enabled)
    if settings.voice_enabled:
        voice_payload = json.dumps(
            {
                "type": "clawdbot-gateway",
                "version": 1,
                "ips": [local_ip],
                "port": settings.port,
                "token": token,
                "protocol": "ws",
            }
        )
        print("\nPair R1 Voice PTT Gateway")
        print("Scan this QR code with your R1 to route native voice prompts:")
        qr2 = qrcode.QRCode()
        qr2.add_data(voice_payload)
        qr2.print_ascii(invert=True)

    print("─" * 60 + "\n")
    return local_ip


def main():
    settings = Settings()

    # Print the QR codes on the console
    print_startup_qr_codes(settings)

    uvicorn.run(
        "warren.app:app",
        host="0.0.0.0",  # Accept connection on all local interfaces
        port=settings.port,
        proxy_headers=True,
        forwarded_allow_ips="*",
        reload=os.environ.get("WARREN_DEV", "") == "1",
    )


if __name__ == "__main__":
    main()
