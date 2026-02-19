"""Tests for auth: QR pairing and token middleware."""

import pytest


@pytest.fixture
async def db():
    from warren.db import Database

    database = Database(":memory:")
    await database.initialize()
    yield database
    await database.close()


class TestGeneratePairingToken:
    async def test_generates_hex_token(self, db):
        from warren.auth import generate_pairing_token

        token = await generate_pairing_token(db)
        assert len(token) == 64  # 32 bytes hex
        assert all(c in "0123456789abcdef" for c in token)

    async def test_token_is_consumable(self, db):
        from warren.auth import generate_pairing_token

        token = await generate_pairing_token(db)
        assert await db.consume_pairing_token(token) is True


class TestConfirmPairing:
    async def test_valid_token_returns_device_token(self, db):
        from warren.auth import generate_pairing_token, confirm_pairing

        pairing_token = await generate_pairing_token(db)
        result = await confirm_pairing(db, pairing_token, device_name="My R1")
        assert "device_token" in result
        assert await db.validate_device_token(result["device_token"]) is True

    async def test_invalid_token_returns_none(self, db):
        from warren.auth import confirm_pairing

        result = await confirm_pairing(db, "bogus", device_name="R1")
        assert result is None

    async def test_reused_token_returns_none(self, db):
        from warren.auth import generate_pairing_token, confirm_pairing

        pairing_token = await generate_pairing_token(db)
        await confirm_pairing(db, pairing_token, device_name="R1")
        result = await confirm_pairing(db, pairing_token, device_name="R1 again")
        assert result is None


class TestQRCode:
    def test_generate_qr_returns_png_bytes(self):
        from warren.auth import generate_qr_png

        png_data = generate_qr_png("https://warren.example.com", "abc123")
        assert png_data[:8] == b"\x89PNG\r\n\x1a\n"  # PNG header

    def test_qr_encodes_url_and_token(self):
        from warren.auth import _qr_payload

        payload = _qr_payload("https://warren.example.com", "abc123")
        assert "warren.example.com" in payload
        assert "abc123" in payload
