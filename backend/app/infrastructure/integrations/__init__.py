from app.infrastructure.integrations.base import (
    ChannelAdapter,
    ChannelCapability,
    HealthCheckResult,
    NormalizedInboundMessage,
    OutboundSendResult,
)
from app.infrastructure.integrations.stubs import InstagramChannelAdapter, WhatsAppChannelAdapter
from app.infrastructure.integrations.telegram import TelegramChannelAdapter

__all__ = [
    "ChannelAdapter",
    "ChannelCapability",
    "HealthCheckResult",
    "NormalizedInboundMessage",
    "OutboundSendResult",
    "TelegramChannelAdapter",
    "WhatsAppChannelAdapter",
    "InstagramChannelAdapter",
]
