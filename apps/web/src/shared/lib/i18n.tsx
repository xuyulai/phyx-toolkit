"use client";
/**
 * Fetches translations from the backend's /api/i18n (which itself auto-
 * detects OS/browser language -- see phyx_shield/i18n.py) and exposes
 * them via a React context + `useT()` hook. No language is hardcoded on
 * the client; `navigator.language` is forwarded as Accept-Language.
 */
import React, { createContext, useContext, useEffect, useState } from "react";

type Strings = Record<string, string>;
const I18nContext = createContext<{ lang: string; strings: Strings }>({ lang: "en", strings: {} });

export function I18nProvider({ children }: { children: React.ReactNode }) {
  const [state, setState] = useState<{ lang: string; strings: Strings }>({ lang: "en", strings: {} });

  useEffect(() => {
    fetch("/api/i18n", { headers: { "Accept-Language": typeof navigator !== "undefined" ? navigator.language : "en" } })
      .then((r) => r.json())
      .then((data) => {
        setState({ lang: data.lang, strings: data.strings });
        if (typeof document !== "undefined") document.documentElement.lang = data.lang;
      })
      .catch(() => void 0);
  }, []);

  return <I18nContext.Provider value={state}>{children}</I18nContext.Provider>;
}

export function useT() {
  const { strings, lang } = useContext(I18nContext);
  const t = (key: string, fallback?: string) => strings[key] ?? fallback ?? key;
  return { t, lang };
}
