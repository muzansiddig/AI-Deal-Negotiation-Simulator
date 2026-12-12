import httpx
import pytest

from app.core.errors import ValidationDomainError
from app.infrastructure.integrations import (
    InstagramChannelAdapter,
    TelegramChannelAdapter,
    WhatsAppChannelAdapter,
)
from app.infrastructure.integrations.telegram import verify_telegram_secret_header

SAMPLE_VALID_TOKEN = "123456789:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw"


def test_telegram_token_validation_and_secret_verification():
    assert TelegramChannelAdapter.validate_bot_token_format(SAMPLE_VALID_TOKEN) == SAMPLE_VALID_TOKEN

    with pytest.raises(ValidationDomainError):
        TelegramChannelAdapter.validate_bot_token_format("not-a-valid-token")

    assert verify_telegram_secret_header("super-secret-token", "super-secret-token") is True
    assert verify_telegram_secret_header("super-secret-token", "wrong-token") is False
    assert verify_telegram_secret_header("super-secret-token", None) is False


def test_telegram_webhook_normalization_and_non_text_ignore():
    adapter = TelegramChannelAdapter()
    payload = {
        "update_id": 99001122,
        "message": {
            "message_id": 42,
            "date": 1730000000,
            "from": {"id": 555111, "first_name": "Nadia", "last_name": "Hassan", "username": "nadiah"},
            "chat": {"id": 555111, "type": "private"},
            "text": "Hello, what is the annual enterprise quote?",
        },
    }
    normalized = adapter.parse_inbound_webhook(payload)
    assert normalized is not None
    assert normalized.provider == "TELEGRAM"
    assert normalized.external_event_id == "99001122"
    assert normalized.external_message_id == "tg:555111:42"
    assert normalized.sender_display_name == "Nadia Hassan"
    assert normalized.sender_username == "nadiah"
    assert "enterprise quote" in normalized.text

    # Non-message Telegram update (e.g. my_chat_member) is ignored safely
    assert adapter.parse_inbound_webhook({"update_id": 99001123, "my_chat_member": {}}) is None

    # Missing update_id raises ValidationError
    with pytest.raises(ValidationDomainError):
        adapter.parse_inbound_webhook({"message": {"text": "hi"}})


def test_telegram_outbound_retry_and_health_check_with_mock_transport():
    attempts = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/getMe"):
            return httpx.Response(
                200,
                json={"ok": True, "result": {"id": 123456789, "username": "nexa_sales_bot"}},
            )
        if request.url.path.endswith("/sendMessage"):
            attempts["count"] += 1
            if attempts["count"] == 1:
                return httpx.Response(503, text="Service Unavailable")
            return httpx.Response(200, json={"ok": True, "result": {"message_id": 777}})
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    adapter = TelegramChannelAdapter(http_transport=transport, max_retries=2)

    health = adapter.check_health(credentials={"bot_token": SAMPLE_VALID_TOKEN}, live_probe=True)
    assert health.healthy is True
    assert health.mode == "LIVE_API"
    assert "@nexa_sales_bot" in health.detail

    result = adapter.send_message(
        credentials={"bot_token": SAMPLE_VALID_TOKEN},
        external_chat_id="555111",
        text="We can offer Net-30 terms.",
        live_delivery=True,
    )
    assert result.delivered is True
    assert result.mode == "LIVE_API"
    assert result.external_message_id == "tg:555111:777"
    assert attempts["count"] == 2  # Retried transient 503 cleanly


def test_whatsapp_and_instagram_stubs_honestly_report_interface_only():
    wa = WhatsAppChannelAdapter()
    ig = InstagramChannelAdapter()

    # Phase 3 upgraded WhatsApp to real Cloud API implementation (with honest external_blocker_notes)
    assert wa.capability().implementation_status == "PRODUCTION_READY"
    assert "Meta Business Account" in wa.capability().external_blocker_notes
    assert wa.send_message(credentials={}, external_chat_id="1", text="hi").delivered is False
    # Instagram remains honestly marked ADAPTER_INTERFACE_ONLY
    assert ig.capability().implementation_status == "ADAPTER_INTERFACE_ONLY"
    assert ig.check_health(credentials={}).healthy is False
