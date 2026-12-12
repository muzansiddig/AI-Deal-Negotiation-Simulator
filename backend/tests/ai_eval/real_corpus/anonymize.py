"""PII anonymizer for real B2B procurement offer corpora (Arabic & English).

Masks:
- Email addresses -> [EMAIL_n]
- Phone / WhatsApp numbers (EN & Arabic-Indic digits) -> [PHONE_n]
- Company names (EN legal suffixes & Arabic شركة/مؤسسة patterns) -> [COMPANY_n]
- Personal names (EN/AR greeting, sender, and signature lines) -> [PERSON_n]

Commercial numbers (unit prices, quantities, totals, ISO dates, payment terms,
warranties) are preserved intact so evaluation ground-truth remains exact.

Usage:
    python -m tests.ai_eval.real_corpus.anonymize --input raw.jsonl --output clean.jsonl
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
from typing import Any

EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")

# International & regional phone/WhatsApp numbers (requires + prefix or clear separators/prefixes
# so 5-6 digit commercial totals like 45000 or ISO dates 2027-03-15 are NOT mistaken for phones)
PHONE_RE = re.compile(
    r"(?<!\w)(?:"
    r"\+[\d٠-٩]{1,3}[\s\-./]?[\d٠-٩]{2,4}[\s\-./]?[\d٠-٩]{3,4}[\s\-./]?[\d٠-٩]{3,4}"
    r"|(?:00[\d٠-٩]{1,3}[\s\-]?[\d٠-٩]{2,4}[\s\-]?[\d٠-٩]{6,8})"
    r"|(?:(?:tel|phone|mobile|mob|whatsapp|wa|cell|هاتف|جوال|موبايل|واتساب)\s*[:#\-]?\s*[\+0٠][\d٠-٩\s\-()]{7,18})"
    r"|(?:\(?05[\d٠-٩]\)?[\s\-]?[\d٠-٩]{3}[\s\-]?[\d٠-٩]{4})"
    r"|(?:01[0125][\d٠-٩]{8})"
    r")(?!\w)",
    re.IGNORECASE,
)

# English company names ending in standard legal/commercial suffixes
COMPANY_EN_RE = re.compile(
    r"\b([A-Z][A-Za-z0-9&'.-]*(?:\s+[A-Z][A-Za-z0-9&'.-]*){0,5}\s+"
    r"(?:LLC|L\.L\.C\.|Ltd\.?|Limited|Inc\.?|Corp\.?|Corporation|GmbH|S\.A\.R\.L\.|PLC|Co\.|"
    r"Trading(?:\s+Co\.?)?|Industries|Industrial(?:\s+Supply)?|Logistics|Enterprises|Group|Solutions))\b"
)

# Arabic company names starting with شركة / مؤسسة / مجموعة
COMPANY_AR_RE = re.compile(
    r"((?:شركة|مؤسسة|مجموعة)\s+[\u0600-\u06FF]+(?:\s+[\u0600-\u06FF]+){0,3}(?:\s+(?:للتجارة|للصناعة|للتوريد|المحدودة|ذ\.م\.م|التجارية))?)"
)

# Personal names in greetings / email headers / signatures (EN + AR)
PERSON_EN_CONTEXT_RE = re.compile(
    r"(\b(?:From|To|Attn|Attention|Dear|Hi|Hello|Regards|Best regards|Best|Thanks|Sincerely|Signed)\s*[:,]?\s*)"
    r"((?:Mr\.?|Ms\.?|Mrs\.?|Dr\.?|Eng\.?\s+)?[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})\b"
)

PERSON_AR_CONTEXT_RE = re.compile(
    r"((?:الأخ|الأخت|السيد|الأستاذ|المهندس|المهندسة|تحياتي|مع التحية|المرسل|أخوكم|أختكم)\s*[:،,]?\s*)"
    r"([\u0600-\u06FF]{2,20}(?:\s+[\u0600-\u06FF]{2,20}){0,2})"
)

# Words that should never be masked as personal names even if capitalized after "Hi/Thanks/From"
NON_NAME_WORDS = {
    "Team",
    "Procurement",
    "Purchasing",
    "Sales",
    "Support",
    "Customer",
    "Supplier",
    "Buyer",
    "Vendor",
    "Department",
    "Manager",
    "Director",
    "Admin",
    "Sir",
    "Madam",
    "All",
    "Everyone",
    "الفريق",
    "المشتريات",
    "المبيعات",
    "المورد",
    "العميل",
    "الإدارة",
}


@dataclass
class AnonymizationResult:
    text: str
    replacements: dict[str, str] = field(default_factory=dict)

    @property
    def redaction_count(self) -> int:
        return len(self.replacements)


class _PlaceholderRegistry:
    def __init__(self) -> None:
        self._counters: dict[str, int] = {}
        self._map: dict[tuple[str, str], str] = {}
        self.replacements: dict[str, str] = {}

    def get_or_create(self, category: str, raw_value: str) -> str:
        norm = raw_value.strip()
        key = (category, norm.lower())
        if key not in self._map:
            idx = self._counters.get(category, 0) + 1
            self._counters[category] = idx
            token = f"[{category}_{idx}]"
            self._map[key] = token
            self.replacements[token] = norm
        return self._map[key]


def anonymize_text(text: str, *, registry: _PlaceholderRegistry | None = None) -> AnonymizationResult:
    """Deterministically mask PII in a single offer text while keeping commercial numbers intact."""
    reg = registry or _PlaceholderRegistry()
    out = text

    # 1. Emails first (so domains don't trigger company/person rules)
    out = EMAIL_RE.sub(lambda m: reg.get_or_create("EMAIL", m.group(0)), out)

    # 2. Phone / WhatsApp numbers (preserve any leading label like "WhatsApp: ")
    def _sub_phone(m: re.Match[str]) -> str:
        full = m.group(0)
        label_match = re.match(
            r"^((?:tel|phone|mobile|mob|whatsapp|wa|cell|هاتف|جوال|موبايل|واتساب)\s*[:#\-]?\s*)(.+)$",
            full,
            re.IGNORECASE,
        )
        if label_match:
            prefix, number = label_match.group(1), label_match.group(2)
            return f"{prefix}{reg.get_or_create('PHONE', number)}"
        return reg.get_or_create("PHONE", full)

    out = PHONE_RE.sub(_sub_phone, out)

    # 3. Company names (EN + AR)
    out = COMPANY_EN_RE.sub(lambda m: reg.get_or_create("COMPANY", m.group(1)), out)
    out = COMPANY_AR_RE.sub(lambda m: reg.get_or_create("COMPANY", m.group(1)), out)

    # 4. Personal names in greeting/header/signature contexts (EN + AR)
    def _sub_person(m: re.Match[str]) -> str:
        prefix, candidate = m.group(1), m.group(2).strip()
        first_word = candidate.split()[0].rstrip(".")
        if candidate in NON_NAME_WORDS or first_word in NON_NAME_WORDS:
            return m.group(0)
        if candidate.startswith("[") and candidate.endswith("]"):
            return m.group(0)
        return f"{prefix}{reg.get_or_create('PERSON', candidate)}"

    out = PERSON_EN_CONTEXT_RE.sub(_sub_person, out)
    out = PERSON_AR_CONTEXT_RE.sub(_sub_person, out)

    return AnonymizationResult(text=out, replacements=dict(reg.replacements))


def anonymize_record(record: dict[str, Any]) -> dict[str, Any]:
    """Anonymize a JSONL corpus record (both `text` and `messages[*].content`) consistently."""
    reg = _PlaceholderRegistry()
    updated = dict(record)
    if isinstance(updated.get("text"), str):
        updated["text"] = anonymize_text(updated["text"], registry=reg).text
    if isinstance(updated.get("messages"), list):
        new_msgs = []
        for msg in updated["messages"]:
            item = dict(msg)
            if isinstance(item.get("content"), str):
                item["content"] = anonymize_text(item["content"], registry=reg).text
            new_msgs.append(item)
        updated["messages"] = new_msgs
    return updated


def anonymize_jsonl_file(input_path: Path, output_path: Path) -> int:
    """Anonymize every JSONL row in `input_path` and write clean UTF-8 JSONL to `output_path`."""
    count = 0
    lines: list[str] = []
    with input_path.open("r", encoding="utf-8") as fh:
        for line in fh:
            stripped = line.strip()
            if not stripped:
                continue
            record = json.loads(stripped)
            clean = anonymize_record(record)
            lines.append(json.dumps(clean, ensure_ascii=False))
            count += 1
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    return count


def main() -> None:
    parser = argparse.ArgumentParser(description="Anonymize PII in procurement offer JSONL files.")
    parser.add_argument("--input", required=True, type=Path, help="Input raw JSONL file.")
    parser.add_argument("--output", required=True, type=Path, help="Output anonymized JSONL file.")
    args = parser.parse_args()
    processed = anonymize_jsonl_file(args.input, args.output)
    print(f"Anonymized {processed} records -> {args.output}")


if __name__ == "__main__":
    main()
