import type { en } from './en';

export type Language = 'vi' | 'en';
export const LANGUAGE_COOKIE = 'ui_language';

/** A text of the interface: the Vietnamese wording, which is also its key. */
export type Message = keyof typeof en;
type Value = string | number | null | undefined;

export interface Translate {
  (message: Message, ...values: Value[]): string;
  language: Language;
  /** For dates and numbers. */
  locale: 'vi-VN' | 'en-GB';
  /** Why the server refused, in the language of the interface; the fallback when it did not say. */
  server: (reply: unknown, fallback: Message) => string;
}

/** The English texts and, as `error.CODE`, the server errors. Null for Vietnamese. */
export type Messages = Readonly<Record<string, string>> | null;

type ServerReply = { code?: unknown; message?: unknown; available_at?: unknown } | null;

export function translator(messages: Messages): Translate {
  const locale = messages ? 'en-GB' : 'vi-VN';
  const t = (message: Message, ...values: Value[]) =>
    (messages?.[message] ?? message).replace(
      /\{(\d+)(?:\|([^|}]*)\|([^}]*))?\}/g,
      (_, index: string, one?: string, many?: string) => {
        const value = values[Number(index)];
        if (one === undefined) return String(value ?? '');
        return (Number(value) === 1 ? one : many) ?? '';
      },
    );
  return Object.assign(t, {
    language: messages ? ('en' as const) : ('vi' as const),
    locale: locale as Translate['locale'],
    server: (reply: unknown, fallback: Message) => {
      const { code, message, available_at } = (reply as ServerReply) ?? {};
      if (!messages) return typeof message === 'string' && message ? message : fallback;
      const known = messages[`error.${String(code)}`];
      if (!known) return t(fallback);
      return typeof available_at === 'number'
        ? `${known} The next one is free on ${new Date(available_at * 1000).toLocaleString(locale, { dateStyle: 'medium', timeStyle: 'short' })}.`
        : known;
    },
  });
}
