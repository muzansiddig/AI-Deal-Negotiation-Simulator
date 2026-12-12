import type { TFunction } from "i18next";

type EnumCategory = "role" | "autonomy" | "plan" | "mode" | "actor" | "provenance" | "status" | "risk" | "auditAction";

/** Translate a backend enum/code into a clean human-friendly label with safe fallback. */
export function labelEnum(t: TFunction, category: EnumCategory, rawValue: string | null | undefined): string {
  if (!rawValue) return "—";
  const key = `enums.${category}.${rawValue}`;
  const translated = t(key, { defaultValue: "" });
  if (translated) return translated;
  return rawValue
    .replace(/[._]+/g, " ")
    .toLowerCase()
    .replace(/\b\w/g, (ch) => ch.toUpperCase());
}

/** Extract clean message text from an approval request's proposed_payload without dumping raw JSON. */
export function extractProposedReplyText(payload: Record<string, unknown> | null | undefined): string {
  if (!payload || typeof payload !== "object") return "";
  for (const k of ["proposed_reply", "reply_text", "message_text", "content", "message"]) {
    const val = payload[k];
    if (typeof val === "string" && val.trim()) return val;
  }
  return "";
}
