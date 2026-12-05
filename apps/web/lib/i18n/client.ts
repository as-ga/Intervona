"use client";

import { useEffect, useState } from "react";
import { getMessages, type Dictionary, type Locale } from "@/lib/i18n";

function resolve(locale: Locale): Dictionary {
  return getMessages(locale);
}

function readLocaleCookie(): Locale {
  if (typeof document === "undefined") return "en";
  const match = document.cookie
    .split("; ")
    .find((c) => c.startsWith("locale="));
  return "en";
}

export function useMessages(): Dictionary {
  const [messages, setMessages] = useState<Dictionary>(() => resolve("en"));
  useEffect(() => {
    setMessages(resolve(readLocaleCookie()));
  }, []);
  return messages;
}

export function useLocale(): Locale {
  const [locale, setLocale] = useState<Locale>("en");
  useEffect(() => {
    setLocale(readLocaleCookie());
  }, []);
  return locale;
}
