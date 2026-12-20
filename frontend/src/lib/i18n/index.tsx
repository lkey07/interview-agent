'use client';

import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { translator, type Language, type Messages, type Translate } from './translate';

export type { Language, Message, Translate } from './translate';

const MessagesContext = createContext<Messages>(null);

export function LanguageProvider({
  messages,
  children,
}: {
  messages: Messages;
  children: ReactNode;
}) {
  return <MessagesContext.Provider value={messages}>{children}</MessagesContext.Provider>;
}

export function useT(): Translate {
  const messages = useContext(MessagesContext);
  return useMemo(() => translator(messages), [messages]);
}

/** The texts of an interview room: English when the interface or the interview is in English. */
export function useRoomMessages(interview: Language): Messages {
  const own = useContext(MessagesContext);
  const [english, setEnglish] = useState<Messages>(null);
  const load = !own && interview === 'en';
  useEffect(() => {
    if (load) void import('./messages').then((module) => setEnglish(module.englishMessages));
  }, [load]);
  return own ?? (load ? english : null);
}

/** The same as useT for the component that itself provides the texts of the room. */
export function useTranslator(messages: Messages): Translate {
  return useMemo(() => translator(messages), [messages]);
}
