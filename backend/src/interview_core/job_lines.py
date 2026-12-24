"""Lines of the job description that no competency of the catalogue covers.

The ones that matter for the work are asked as topics of their own. A line keeps its id from interview to
interview, so its scores add up like those of any other topic.
"""

import hashlib
import re
import unicodedata

from .contracts import CandidateMemory, OtherRequirement

_PREFIX = 'jdline_'


def _words(line: str) -> str:
    return ' '.join(re.findall(r'[\w+#]+(?:\.[\w+#]+)*', unicodedata.normalize('NFC', line).casefold()))


def same_line(one: str, other: str) -> bool:
    """The model does not always cut a line of the job description at the same words."""
    one, other = f' {_words(one)} ', f' {_words(other)} '
    return one in other or other in one


def is_job_line(competency_id: str) -> bool:
    return competency_id.startswith(_PREFIX)


def job_line_id(quote: str) -> str:
    return _PREFIX + hashlib.sha256(_words(quote).encode()).hexdigest()[:10]


def choose_job_lines(lines: list[OtherRequirement], count: int, *, jd_id: str, memory: CandidateMemory | None,
                     preferred_too: bool) -> dict[str, OtherRequirement]:
    """The lines most worth a question, by topic id: what was weak before what was never asked, and the main
    work of the job before what is only preferred. The latter waits for the second interview for this job,
    unless ``preferred_too``."""
    earlier = [target for target in (memory.job_targets if memory else []) if target.jd_id == jd_id]
    asked = {item.competency_id: item.quote for target in earlier for item in target.requirements
             if is_job_line(item.competency_id)}
    weak = set(memory.weak_competencies) if memory else set()
    proven = {key for session in (memory.sessions if memory else []) for key in session.scores} - weak
    found: dict[str, OtherRequirement] = {}
    for line in lines:
        if line.competency_id is None and (
                line.importance == 'core' or line.importance == 'plus' and (preferred_too or earlier)):
            known = next((key for key, quote in asked.items() if same_line(quote, line.quote)), None)
            found.setdefault(known or job_line_id(line.quote), line)
    ranked = sorted(found, key=lambda key: (0 if key in weak else 2 if key in proven else 1,
                                            found[key].importance != 'core'))
    return {key: found[key] for key in ranked[:count]}
