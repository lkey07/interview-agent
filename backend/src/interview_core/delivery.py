"""How the candidate spoke: length, pace, pauses and filler sounds. No model is asked: the browser
measures the timing from the loudness of the microphone and the words come from the transcript."""

import re
import unicodedata

from .answers import answers_question, is_dont_know_turn, is_skip_turn, says_nothing

# A silence this long in the middle of an answer is noticed by the listener.
LONG_PAUSE_MS = 3000
# Words a minute, long pauses left out. Vietnamese words are syllables: read aloud they come at about
# 5 a second (Coupé et al. 2019), conversation is slower. The ranges are wide on purpose.
PACE = {'vi': (120, 290), 'en': (100, 190)}
# Sounds that say nothing. Speech recognition drops most of them, so what is counted was said at least.
FILLERS = {
    'vi': {'à', 'ừ', 'ừm', 'ừa', 'ờ', 'ờm', 'ơ', 'ư', 'hừm', 'ậm', 'ừmm', 'ờmm'},
    'en': {'um', 'umm', 'uh', 'uhh', 'uhm', 'er', 'erm', 'hmm', 'mm', 'ah'},
}


def _words(text: str) -> list[str]:
    return re.findall(r'[^\W_]+', unicodedata.normalize('NFC', text).lower())


def _notes(item: dict, language: str) -> list[str]:
    notes = []
    if item.get('pauses', 0) >= 2 or item.get('longest_pause_seconds', 0) >= 6:
        notes.append('long_pauses')
    if item.get('wait_seconds', 0) >= 10:
        notes.append('slow_start')
    slow, fast = PACE[language]
    if item.get('pace') is not None:
        if item['pace'] > fast:
            notes.append('fast')
        elif item['pace'] < slow:
            notes.append('slow')
    if item['fillers'] >= 3 and item['fillers'] * 100 >= 5 * item['words']:
        notes.append('fillers')
    if 'talk_seconds' in item:
        if item['talk_seconds'] < 15 and item['words'] < 40:
            notes.append('short')
        elif item['talk_seconds'] > 180:
            notes.append('long')
    return notes


def question_delivery(question_id: str, turns, timings: dict, language: str) -> dict:
    """What can be said about the spoken answers to one question, and what to change."""
    language = language if language in PACE else 'en'
    fillers = FILLERS[language]
    words = {turn.turn_id: _words(turn.text) for turn in turns}
    item = {
        'question_id': question_id,
        'words': sum(len(w) for w in words.values()),
        'fillers': sum(word in fillers for w in words.values() for word in w),
    }
    timed = [(timings[turn.turn_id], words[turn.turn_id]) for turn in turns if turn.turn_id in timings]
    if timed:
        talk = sum(timing.talk_ms for timing, _ in timed)
        pauses = [pause for timing, _ in timed for pause in timing.pauses_ms]
        long_pauses = [pause for pause in pauses if pause >= LONG_PAUSE_MS]
        speaking = talk - sum(pauses)
        timed_words = sum(len(w) for _, w in timed)
        item.update(
            talk_seconds=round(talk / 1000),
            # Too little speech says nothing about a pace.
            pace=round(timed_words * 60_000 / speaking) if speaking >= 10_000 and timed_words >= 20 else None,
            pauses=len(long_pauses),
            longest_pause_seconds=round(max(long_pauses, default=0) / 1000),
            wait_seconds=round(max(timing.wait_ms for timing, _ in timed) / 1000),
        )
    item['notes'] = _notes(item, language)
    return item


def delivery(state) -> list[dict]:
    """One entry per question with a spoken answer, in the order they were asked."""
    spoken: dict[str, list] = {}
    for turn in state.transcript:
        if (turn.input_mode == 'voice' and answers_question(turn) and not says_nothing(turn.text)
                and not is_skip_turn(turn) and not is_dont_know_turn(turn)):
            spoken.setdefault(turn.question_id, []).append(turn)
    return [question_delivery(question_id, turns, state.speech_timings, state.config.language)
            for question_id, turns in spoken.items()]
