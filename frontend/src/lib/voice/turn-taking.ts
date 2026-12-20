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

/** Milliseconds of silence after which this much of an answer counts as complete. */
export function patience(text: string): number {
  const trimmed = text.trim().normalize('NFC').toLowerCase();
  if (/(,|:|;|-|–|…|\.\.\.)$/.test(trimmed)) return 5000;
  const words = trimmed.replace(/[.?!]+$/, '').split(/\s+/);
  if (GOES_ON.has(words[words.length - 1])) return 5000;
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
