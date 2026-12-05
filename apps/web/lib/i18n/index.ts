import { en, type Messages } from "./messages/en";

export type Locale = "en";

export const DEFAULT_LOCALE: Locale = "en";

export type Dictionary = Messages;

const dictionaries: Record<Locale, Dictionary> = { en };

export function getMessages(locale: Locale = DEFAULT_LOCALE): Dictionary {
  return dictionaries[locale] ?? en;
}

export function t(messages: Dictionary, key: string): string {
  const value = key
    .split(".")
    .reduce<unknown>(
      (acc, part) =>
        acc && typeof acc === "object"
          ? (acc as Record<string, unknown>)[part]
          : undefined,
      messages,
    );
  return typeof value === "string" ? value : key;
}

export { en };
export type { Messages };
