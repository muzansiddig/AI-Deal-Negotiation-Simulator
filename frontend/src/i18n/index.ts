import i18n from "i18next";
import { initReactI18next } from "react-i18next";
import { ar } from "./ar";
import { en } from "./en";

const STORAGE_KEY = "nexanegotiation_lang";

export type SupportedLanguage = "en" | "ar";

export function applyDocumentDirection(lang: SupportedLanguage): void {
  if (typeof document !== "undefined") {
    document.documentElement.lang = lang;
    document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
  }
}

function getInitialLanguage(): SupportedLanguage {
  if (typeof window !== "undefined") {
    try {
      const saved = window.localStorage.getItem(STORAGE_KEY);
      if (saved === "ar" || saved === "en") {
        return saved;
      }
    } catch {
      // Ignore storage access errors in private browsing or test sandboxes
    }
  }
  return "en";
}

const initialLang = getInitialLanguage();

void i18n.use(initReactI18next).init({
  resources: {
    en: { translation: en },
    ar: { translation: ar },
  },
  lng: initialLang,
  fallbackLng: "en",
  interpolation: { escapeValue: false },
});

applyDocumentDirection(initialLang);

export function setAppLanguage(lang: SupportedLanguage): void {
  void i18n.changeLanguage(lang);
  applyDocumentDirection(lang);
  if (typeof window !== "undefined") {
    try {
      window.localStorage.setItem(STORAGE_KEY, lang);
    } catch {
      // Ignore storage errors
    }
  }
}

export default i18n;
