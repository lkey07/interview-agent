import { cookies } from 'next/headers';
import { englishMessages } from './messages';
import { LANGUAGE_COOKIE, translator, type Messages } from './translate';

/** The texts for the language the visitor chose; Vietnamese until they choose. */
export async function getMessages(): Promise<Messages> {
  return (await cookies()).get(LANGUAGE_COOKIE)?.value === 'en' ? englishMessages : null;
}

export async function getT() {
  return translator(await getMessages());
}
