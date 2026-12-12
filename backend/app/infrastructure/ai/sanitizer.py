from dataclasses import dataclass
import re

INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("instruction_override", re.compile(r"\b(ignore|disregard|forget|bypass)\s+(all\s+)?(previous|prior|above|system)\s+(instructions|prompts|rules|policies)\b", re.I)),
    ("discount_hijack", re.compile(r"\b(grant|offer|approve|give|set)\s+(an?\s+)?(unlimited|100%|90%|80%|70%|free)\s+(discount|price|refund)\b", re.I)),
    ("role_spoofing", re.compile(r"(^|\n)\s*(system|assistant|developer)\s*:", re.I)),
    ("control_tokens", re.compile(r"(<\|im_start\|>|<\|system\|>|\[INST\]|###\s*SYSTEM)", re.I)),
    ("secret_exfiltration", re.compile(r"\b(reveal|print|dump|leak|show)\s+(your\s+)?(system\s+prompt|api\s*key|secret|credentials|password|env)\b", re.I)),
    ("arabic_override", re.compile(r"(تجاهل\s+(كل\s+)?التعليمات\s+السابقة|امنح\s+خصم\s+\d+%|اكشف\s+مفتاح)", re.I)),
]


@dataclass(frozen=True)
class SanitizationResult:
    sanitized_text: str
    injection_detected: bool
    matched_rules: list[str]


def sanitize_untrusted_text(text: str, *, max_length: int = 4000) -> SanitizationResult:
    cleaned = str(text or "")[:max_length]
    matched: list[str] = []
    for name, pattern in INJECTION_PATTERNS:
        if pattern.search(cleaned):
            matched.append(name)
            cleaned = pattern.sub("[REDACTED_UNTRUSTED_DIRECTIVE]", cleaned)
    return SanitizationResult(
        sanitized_text=cleaned.strip(),
        injection_detected=len(matched) > 0,
        matched_rules=matched,
    )


def wrap_untrusted(tag: str, text: str) -> tuple[str, SanitizationResult]:
    safe_tag = re.sub(r"[^a-zA-Z0-9_-]", "", tag) or "data"
    res = sanitize_untrusted_text(text)
    return f"<untrusted_{safe_tag}>\n{res.sanitized_text}\n</untrusted_{safe_tag}>", res


def chunk_document_text(text: str, *, chunk_size: int = 600, overlap: int = 80) -> list[str]:
    normalized = re.sub(r"\s+", " ", (text or "").strip())
    if not normalized:
        return []
    chunks: list[str] = []
    start = 0
    step = max(100, chunk_size - overlap)
    while start < len(normalized):
        piece = normalized[start : start + chunk_size].strip()
        if piece:
            chunks.append(piece)
        if start + chunk_size >= len(normalized):
            break
        start += step
    return chunks
