from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ChannelCapability:
    provider: str
    implementation_status: str  # "PRODUCTION_READY" | "ADAPTER_INTERFACE_ONLY"
    supports_inbound_webhooks: bool
    supports_outbound_messaging: bool
    required_credentials: list[str]
    external_blocker_notes: str


@dataclass(frozen=True)
class NormalizedInboundMessage:
    provider: str
    external_event_id: str
    external_message_id: str
    external_chat_id: str
    external_sender_id: str
    sender_display_name: str
    sender_username: str | None
    text: str
    raw_metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class OutboundSendResult:
    delivered: bool
    mode: str  # "LIVE_API" | "OFFLINE_RECORDED" | "ERROR"
    external_message_id: str | None = None
    error_code: str | None = None
    error_message: str | None = None


@dataclass(frozen=True)
class HealthCheckResult:
    healthy: bool
    mode: str  # "LIVE_API" | "CONFIG_VALIDATED_OFFLINE" | "ERROR"
    detail: str
    external_account_id: str | None = None


class ChannelAdapter(ABC):
    provider: str

    @abstractmethod
    def capability(self) -> ChannelCapability:
        raise NotImplementedError

    @abstractmethod
    def parse_inbound_webhook(self, payload: dict[str, Any]) -> NormalizedInboundMessage | None:
        raise NotImplementedError

    @abstractmethod
    def send_message(
        self,
        *,
        credentials: dict[str, Any],
        external_chat_id: str,
        text: str,
        live_delivery: bool = False,
    ) -> OutboundSendResult:
        raise NotImplementedError

    @abstractmethod
    def check_health(
        self,
        *,
        credentials: dict[str, Any],
        live_probe: bool = False,
    ) -> HealthCheckResult:
        raise NotImplementedError
