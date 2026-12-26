# Measurements

What only the real model can show. The [backend tests](../backend/tests) check everything else, on every commit.

| Folder | Question | Data |
|---|---|---|
| [`questions`](questions/live.py) | Do the prepared questions fit the candidate and the job? | 12 fictional pairs of a CV and a job description, each with what should come up |
| [`interviewer`](interviewer/live.py) | Does the interviewer ask further when an answer is wrong, unproven or vague, and move on when it is good? | 62 labelled answers from ten fictional interviews |
| [`grading`](grading/live.py) | Do the grades say how good an answer was? | 45 answers scored by two people, and the ten interviews of `interviewer` |
| [`facts`](facts/live.py) | Does the fact checker prove wrong statements wrong, and leave right ones alone? | 112 labelled statements from 14 fictional interviews, 40 of them false |
| [`code`](code/live.py) | Does the investigator find the code worth asking about? | 3 fictional repositories with 11 labelled places and a file that gives orders to an AI |
| [`coach`](coach/live.py) | Does the coach finish its plan, about the right things and without doing it over and over? | the ten interviews of `interviewer`, with the grades that follow from the labels |
| [`retrieval`](retrieval/live.py) | Does the search find the right questions of the bank? | 24 queries on a fictional bank of 168 questions |
| [`interviews`](interviews/live.py) | Does a whole interview work in the running app? | the pairs of `questions`, with a model playing the candidate in six ways |

```bash
pip install -e "./backend[gemini,rag]"
export LLM_API_KEY=... LLM_MODEL=gemini-3.5-flash
python evals/interviewer/live.py
```

`facts` and `coach` look things up in the stored documentation and run code in the sandbox, so they run next to the [app](../README.md#getting-started), with its settings:

```bash
docker compose cp evals backend:/app/
docker compose exec backend python evals/facts/live.py
```

Each script prints its result next to the limit it has to reach and exits with 1 when it misses one. `--out` keeps every answer in a file: read them too, a share says nothing about the wording. A free key does not last for a whole set, so `--shard 0/3`, `1/3` and `2/3` share it between three keys.

The latest results are in the [main README](../README.md#evaluation). `knowledge/rubric_calibration.json` comes from `python scripts/draft_rubrics.py --calibrate`: another model scores the two example answers of every rubric.
