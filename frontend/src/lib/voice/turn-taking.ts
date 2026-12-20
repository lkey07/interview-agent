/**
 * When has the candidate finished speaking? Silence alone is a poor sign: people pause to think in
 * the middle of an answer, and being cut off is what they dislike most about talking to a machine.
 */

/** Words after which a sentence goes on. */
const GOES_ON = new Set(
  (
    'và nhưng mà vì nên là thì hoặc hay với của để nếu khi do bởi như cho từ trong ở các những một mỗi cái rằng tức ' +
    'à ừ ừm ờ ờm kiểu sau gồm ' +
    'and but because so or the a an to of with that which if when is are was for in on at from by as than then like um uh ' +
    'my our its this these some'
  ).split(' '),
);

/** Sounds and words that say nothing on their own. */
const FILLERS = new Set('ô ồ ơ ôi á ạ dạ ừm ờm hừm um uh er erm hm hmm oh well ok okay'.split(' '));

/** "Give me a moment", said last. */
const ASKS_FOR_TIME = new RegExp(
  '(?:^|[.,;:!?…]\\s*)(?:(?:dạ|à|ừ|ờ|ừm|vâng|ok|okay|uh|um|so|well|just|please|anh|chị|bạn)[\\s,]+)*(?:' +
    '(?:để|cho|đợi|chờ)(?: (?:em|tôi|mình|con))?(?: xin)?(?: (?:suy nghĩ|nghĩ|nhớ|xem|ngẫm))?' +
    '(?: (?:lại|thêm|đã|một|1|chút|tí|lát|xíu|giây|phút|nhé|nha|ạ))+|' +
    '(?:để|cho) (?:em|tôi|mình|con) (?:xin )?(?:suy nghĩ|nghĩ|nhớ|xem)|từ từ(?: (?:đã|nhé|ạ))*|' +
    'let me (?:think|see)(?: about (?:it|that))?(?: for)?(?: an?| one)?(?: (?:second|sec|moment|minute|bit))?|' +
    '(?:give me |just )?(?:an?|one) (?:second|sec|moment|minute)|hold on|wait' +
    ')(?:,? please)?[.!…\\s]*$',
);

/**
 * Milliseconds of silence after which this much of an answer counts as complete. Infinity when it
 * is not an answer yet: then only the candidate can send it.
 */
export function patience(text: string): number {
  const trimmed = text.trim().normalize('NFC').toLowerCase();
  if (ASKS_FOR_TIME.test(trimmed)) return Infinity;
  const words = wordsOf(trimmed);
  const goesOn =
    /(,|:|;|-|–|…|\.\.\.)$/.test(trimmed) || GOES_ON.has(words[words.length - 1] ?? '');
  if (words.every((word) => FILLERS.has(word) || GOES_ON.has(word))) return Infinity;
  if (goesOn) return words.length < 6 ? 10_000 : 5000;
  return words.length < 4 ? 4000 : 2500;
}

const wordsOf = (text: string) =>
  text
    .normalize('NFC')
    .toLowerCase()
    .match(/[\p{L}\p{N}]+/gu) ?? [];
export const wordCount = (text: string) => wordsOf(text).length;

/** True when what the microphone heard is the question itself, coming out of the speakers. */
export function isEcho(heard: string, question: string): boolean {
  const spoken = new Set(wordsOf(question));
  const words = wordsOf(heard);
  return words.length > 0 && words.filter((word) => spoken.has(word)).length / words.length >= 0.75;
}

/** Tells speech from the noise of the room by loudness; takes one value per chunk. */
export class SpeechDetector {
  /** A quiet room to begin with: someone may talk from the first moment. */
  private recent = [0.005];

  /** The quietest chunk of the last three seconds: speech has gaps, a fan has not. */
  push(level: number): { speaking: boolean; loud: boolean } {
    this.recent.push(level);
    if (this.recent.length > 30) this.recent.shift();
    const noise = Math.min(...this.recent);
    return {
      speaking: level > Math.max(0.01, noise * 2.5),
      // For interrupting: the remains of the interviewer's own voice must not count.
      loud: level > Math.max(0.025, noise * 4),
    };
  }
}
