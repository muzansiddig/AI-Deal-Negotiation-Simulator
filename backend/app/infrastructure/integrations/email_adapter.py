"""Email Channel Adapter (IMAP/SMTP + RFC-5322 Inbound Webhook/MIME Normalization).

Implements:
- Encrypted mailbox credentials validation (reuses existing Fernet encryption in channel_service)
- Deterministic conversation threading via RFC-5322 `References` / `In-Reply-To` / `Message-ID` + normalized subject
- Strict idempotency keyed on normalized `Message-ID`
- Outbound threaded email replies (SMTP STARTTLS/SSL or injectable transport; OFFLINE_RECORDED safe mode)
- Mailbox health check (IMAP4_SSL probe or offline config validation)
"""

from __future__ import annotations

from email import message_from_string, policy
from email.message import EmailMessage
from email.utils import make_msgid, parseaddr
import hashlib
import imaplib
import re
import smtplib
from typing import Any, Callable

from app.core.errors import ValidationDomainError
from app.infrastructure.integrations.base import (
    ChannelAdapter,
    ChannelCapability,
    HealthCheckResult,
    NormalizedInboundMessage,
    OutboundSendResult,
)

EMAIL_ADDR_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
SUBJECT_PREFIX_RE = re.compile(r"^(?:\s*(?:re|fwd|fw|رد|إعادة\s*توجيه)\s*[:：]\s*)+", re.IGNORECASE)
MSG_ID_TOKEN_RE = re.compile(r"<[^>]+>")


def normalize_message_id(raw: str | None) -> str:
    """Normalize an RFC-5322 Message-ID into a canonical `<id@domain>` token."""
    cleaned = (raw or "").strip()
    if not cleaned:
        return ""
    m = MSG_ID_TOKEN_RE.search(cleaned)
    if m:
        return m.group(0).lower()
    return f"<{cleaned.strip('<>').lower()}>"


def normalize_subject(subject: str | None) -> str:
    cleaned = SUBJECT_PREFIX_RE.sub("", (subject or "").strip()).strip()
    return re.sub(r"\s+", " ", cleaned)


def compute_email_thread_key(
    *,
    message_id: str,
    in_reply_to: str | None = None,
    references: list[str] | str | None = None,
    subject: str | None = None,
    sender_email: str | None = None,
) -> str:
    """Compute a stable RFC-5322 conversation thread identifier for email threads.

    Priority (strict RFC-5322 threading):
    1. Root Message-ID from `References` header (first valid ID)
    2. `In-Reply-To` Message-ID
    3. The message's own `Message-ID` (so replies referencing this root message compute the exact same key)
    4. Fallback to normalized subject + sender address when no Message-ID exists
    """
    ref_list: list[str] = []
    if isinstance(references, list):
        ref_list = [normalize_message_id(r) for r in references if normalize_message_id(r)]
    elif isinstance(references, str) and references.strip():
        found = MSG_ID_TOKEN_RE.findall(references)
        ref_list = [normalize_message_id(r) for r in (found or references.split()) if normalize_message_id(r)]

    if ref_list:
        root_id = ref_list[0]
        digest = hashlib.sha256(root_id.encode("utf-8")).hexdigest()[:20]
        return f"email-thread:{digest}"

    reply_id = normalize_message_id(in_reply_to)
    if reply_id:
        digest = hashlib.sha256(reply_id.encode("utf-8")).hexdigest()[:20]
        return f"email-thread:{digest}"

    norm_mid = normalize_message_id(message_id)
    if norm_mid:
        digest = hashlib.sha256(norm_mid.encode("utf-8")).hexdigest()[:20]
        return f"email-thread:{digest}"

    norm_subj = normalize_subject(subject).lower()
    sender_part = (sender_email or "").strip().lower()
    digest = hashlib.sha256(f"{sender_part}|{norm_subj}".encode("utf-8")).hexdigest()[:20]
    return f"email-thread:{digest}"


def _extract_plain_text_from_mime(raw_rfc822: str) -> dict[str, Any]:
    msg = message_from_string(raw_rfc822, policy=policy.default)
    body = ""
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_type() == "text/plain" and "attachment" not in str(part.get("Content-Disposition") or "").lower():
                payload = part.get_content()
                if isinstance(payload, str) and payload.strip():
                    body = payload.strip()
                    break
    else:
        content = msg.get_content()
        body = content.strip() if isinstance(content, str) else ""

    return {
        "message_id": str(msg.get("Message-ID") or ""),
        "in_reply_to": str(msg.get("In-Reply-To") or ""),
        "references": str(msg.get("References") or ""),
        "from": str(msg.get("From") or ""),
        "to": str(msg.get("To") or ""),
        "subject": str(msg.get("Subject") or ""),
        "date": str(msg.get("Date") or ""),
        "text": body,
    }


SmtpSendHook = Callable[[EmailMessage, dict[str, Any]], None]
ImapFactoryHook = Callable[[str, int], Any]


class EmailChannelAdapter(ChannelAdapter):
    """IMAP/SMTP + RFC-5322 Email Channel Adapter with deterministic threading and Message-ID idempotency."""

    provider = "EMAIL"

    def __init__(
        self,
        *,
        timeout_seconds: float = 10.0,
        smtp_sender: SmtpSendHook | None = None,
        imap_factory: ImapFactoryHook | None = None,
    ) -> None:
        self.timeout_seconds = timeout_seconds
        self.smtp_sender = smtp_sender
        self.imap_factory = imap_factory

    def capability(self) -> ChannelCapability:
        return ChannelCapability(
            provider=self.provider,
            implementation_status="PRODUCTION_READY",
            supports_inbound_webhooks=True,
            supports_outbound_messaging=True,
            required_credentials=["email_address", "imap_host", "smtp_host", "username", "password"],
            external_blocker_notes=(
                "Live IMAP mailbox polling and SMTP relay require valid mailbox credentials (or Gmail App "
                "Password / OAuth2 token) and outbound network access. Inbound RFC-5322 ingestion, thread "
                "correlation, Message-ID idempotency, Fernet credential encryption, and offline recorded "
                "replies operate fully without external credentials."
            ),
        )

    @staticmethod
    def validate_credentials(credentials: dict[str, Any]) -> dict[str, Any]:
        email_address = str(credentials.get("email_address") or "").strip().lower()
        imap_host = str(credentials.get("imap_host") or "").strip()
        smtp_host = str(credentials.get("smtp_host") or "").strip()
        username = str(credentials.get("username") or email_address).strip()
        password = str(credentials.get("password") or credentials.get("oauth_token") or "").strip()
        imap_port = int(credentials.get("imap_port") or 993)
        smtp_port = int(credentials.get("smtp_port") or 587)
        use_tls = bool(credentials.get("use_tls", True))

        if not EMAIL_ADDR_RE.match(email_address):
            raise ValidationDomainError("Invalid email_address for Email channel.")
        if not imap_host or "." not in imap_host:
            raise ValidationDomainError("Invalid imap_host for Email channel.")
        if not smtp_host or "." not in smtp_host:
            raise ValidationDomainError("Invalid smtp_host for Email channel.")
        if not username or len(password) < 6:
            raise ValidationDomainError("Email channel requires username and password/oauth_token (>= 6 chars).")
        if not (1 <= imap_port <= 65535 and 1 <= smtp_port <= 65535):
            raise ValidationDomainError("IMAP and SMTP ports must be valid TCP port numbers (1-65535).")

        return {
            "email_address": email_address,
            "imap_host": imap_host,
            "imap_port": imap_port,
            "smtp_host": smtp_host,
            "smtp_port": smtp_port,
            "username": username,
            "password": password,
            "use_tls": use_tls,
        }

    def parse_inbound_webhook(self, payload: dict[str, Any]) -> NormalizedInboundMessage | None:
        """Normalize an inbound email JSON payload or raw RFC-5322 MIME message."""
        data = _extract_plain_text_from_mime(payload["raw_rfc822"]) if payload.get("raw_rfc822") else payload

        raw_msg_id = str(data.get("message_id") or data.get("Message-ID") or "").strip()
        norm_msg_id = normalize_message_id(raw_msg_id)
        if not norm_msg_id:
            raise ValidationDomainError("Inbound email payload missing required 'message_id' (RFC-5322 Message-ID).")

        raw_from = str(data.get("from") or data.get("sender_email") or "").strip()
        display_name, sender_email = parseaddr(raw_from)
        sender_email = sender_email.strip().lower()
        if not EMAIL_ADDR_RE.match(sender_email):
            raise ValidationDomainError("Inbound email payload missing a valid sender email address.")

        text = str(data.get("text") or data.get("body") or "").strip()
        if not text:
            return None

        subject = str(data.get("subject") or "").strip()
        in_reply_to = normalize_message_id(str(data.get("in_reply_to") or data.get("In-Reply-To") or ""))
        references_raw = data.get("references") or data.get("References")
        thread_key = compute_email_thread_key(
            message_id=norm_msg_id,
            in_reply_to=in_reply_to or None,
            references=references_raw,
            subject=subject,
            sender_email=sender_email,
        )

        clean_name = display_name.strip() or str(data.get("sender_name") or "").strip() or sender_email.split("@", 1)[0]
        return NormalizedInboundMessage(
            provider=self.provider,
            external_event_id=norm_msg_id,
            external_message_id=norm_msg_id,
            external_chat_id=thread_key,
            external_sender_id=sender_email,
            sender_display_name=clean_name,
            sender_username=sender_email,
            text=text,
            raw_metadata={
                "email_message_id": norm_msg_id,
                "email_thread_key": thread_key,
                "in_reply_to": in_reply_to or None,
                "references": references_raw,
                "subject": subject or "Email Inquiry",
                "normalized_subject": normalize_subject(subject),
                "sender_email": sender_email,
                "date": data.get("date"),
            },
        )

    def send_message(
        self,
        *,
        credentials: dict[str, Any],
        external_chat_id: str,
        text: str,
        live_delivery: bool = False,
        subject: str = "Re: Commercial Negotiation",
        in_reply_to: str | None = None,
        references: str | None = None,
    ) -> OutboundSendResult:
        try:
            validated = self.validate_credentials(credentials)
        except ValidationDomainError as exc:
            return OutboundSendResult(
                delivered=False,
                mode="ERROR",
                error_code="INVALID_EMAIL_CREDENTIALS",
                error_message=str(exc),
            )

        recipient = external_chat_id.strip().lower()
        if not EMAIL_ADDR_RE.match(recipient):
            return OutboundSendResult(
                delivered=False,
                mode="ERROR",
                error_code="INVALID_RECIPIENT_EMAIL",
                error_message=f"Invalid recipient email address: {recipient}",
            )

        out_msg_id = make_msgid(domain=validated["email_address"].split("@", 1)[1])
        email_msg = EmailMessage()
        email_msg["From"] = validated["email_address"]
        email_msg["To"] = recipient
        email_msg["Subject"] = subject if subject.lower().startswith("re:") else f"Re: {subject}"
        email_msg["Message-ID"] = out_msg_id
        if in_reply_to:
            norm_reply = normalize_message_id(in_reply_to)
            email_msg["In-Reply-To"] = norm_reply
            email_msg["References"] = references or norm_reply
        email_msg.set_content(text)

        if not live_delivery and self.smtp_sender is None:
            return OutboundSendResult(
                delivered=False,
                mode="OFFLINE_RECORDED",
                external_message_id=out_msg_id.lower(),
                error_code=None,
                error_message=(
                    "Outbound email reply saved in NexaNegotiation conversation history. "
                    "Enable live_delivery=true with reachable SMTP credentials to transmit externally."
                ),
            )

        try:
            if self.smtp_sender is not None:
                self.smtp_sender(email_msg, validated)
            else:
                if validated["smtp_port"] == 465:
                    with smtplib.SMTP_SSL(validated["smtp_host"], validated["smtp_port"], timeout=self.timeout_seconds) as srv:
                        srv.login(validated["username"], validated["password"])
                        srv.send_message(email_msg)
                else:
                    with smtplib.SMTP(validated["smtp_host"], validated["smtp_port"], timeout=self.timeout_seconds) as srv:
                        if validated["use_tls"]:
                            srv.starttls()
                        srv.login(validated["username"], validated["password"])
                        srv.send_message(email_msg)
            return OutboundSendResult(
                delivered=True,
                mode="LIVE_API",
                external_message_id=out_msg_id.lower(),
            )
        except Exception:
            return OutboundSendResult(
                delivered=False,
                mode="ERROR",
                error_code="SMTP_DELIVERY_ERROR",
                error_message="Unable to deliver email through the configured mail server. Please verify mail settings.",
            )

    def check_health(
        self,
        *,
        credentials: dict[str, Any],
        live_probe: bool = False,
    ) -> HealthCheckResult:
        try:
            validated = self.validate_credentials(credentials)
        except ValidationDomainError as exc:
            return HealthCheckResult(healthy=False, mode="ERROR", detail=str(exc))

        if not live_probe and self.imap_factory is None:
            return HealthCheckResult(
                healthy=True,
                mode="CONFIG_VALIDATED_OFFLINE",
                detail=(
                    f"Email credentials for {validated['email_address']} encrypted and format-verified locally. "
                    "Pass live_probe=true with network access to verify IMAP login."
                ),
                external_account_id=validated["email_address"],
            )

        try:
            factory = self.imap_factory or (
                lambda host, port: imaplib.IMAP4_SSL(host, port, timeout=self.timeout_seconds)
            )
            client = factory(validated["imap_host"], validated["imap_port"])
            try:
                client.login(validated["username"], validated["password"])
                client.noop()
            finally:
                try:
                    client.logout()
                except Exception:
                    pass
            return HealthCheckResult(
                healthy=True,
                mode="LIVE_API",
                detail=f"IMAP mailbox reachable ({validated['email_address']} via {validated['imap_host']}).",
                external_account_id=validated["email_address"],
            )
        except Exception as exc:
            return HealthCheckResult(
                healthy=False,
                mode="ERROR",
                detail=f"IMAP health check failed: {exc}",
            )
