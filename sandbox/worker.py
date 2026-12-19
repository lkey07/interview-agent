"""A PostgreSQL-backed queue. Losing the worker rolls back the claim for a retry."""

import json
import logging
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from interview_app.features.coding.bank import VERSION
from interview_app.features.coding.review import make_review

logging.basicConfig(level=logging.INFO)


def grade(row, compiled):
    system_error = {
        "verdict": "Judge Error", "error": "Bộ chấm tạm thời không khả dụng.",
        "passed": 0, "failed": 0, "errors": 1, "timeout": False,
        "stdout_truncated": False, "runtime_ms": 0,
    }
    if row["version"] != VERSION:
        return system_error
    script = str(Path(__file__).with_name("judge.py"))
    for attempt in range(3):
        try:
            if not Path(compiled).is_file():
                temporary = compiled + ".tmp"
                subprocess.run([sys.executable, script, "--compile", temporary],
                               check=True, timeout=90)
                os.replace(temporary, compiled)
            process = subprocess.run(
                [sys.executable, script, compiled], input=json.dumps(row), text=True,
                capture_output=True, check=True, timeout=310,
                env={key: os.environ[key] for key in ("PATH", "PYTHONPATH", "PYTHON_WASI_ROOT")
                     if key in os.environ},
            )
            result = json.loads(process.stdout)
            if not isinstance(result, dict) or "verdict" not in result:
                raise ValueError("Missing verdict")
            return result
        except (OSError, subprocess.SubprocessError, ValueError):
            logging.warning("Sandbox unavailable on attempt %s/3", attempt + 1)
    return system_error


def work(db, compiled):
    with db.transaction():
        row = db.execute(
            """
            SELECT id::text, version, problem_id, source, mode, custom_cases, official
            FROM coding_submissions
            WHERE result IS NULL
            ORDER BY created_at
            FOR UPDATE SKIP LOCKED
            LIMIT 1
            """
        ).fetchone()
        if row is None:
            return False
        result = grade(row, compiled)
        review = None
        if row["official"] and result["verdict"] != "Judge Error":
            review = Jsonb(make_review(row["source"], result["verdict"]))
        db.execute(
            """UPDATE coding_submissions SET result=%s, review=COALESCE(%s,review),
               source=CASE WHEN official THEN source END, custom_cases=NULL WHERE id=%s""",
            (Jsonb(result), review, row["id"]),
        )
    return True


def serve(compiled):
    logging.info("Coding worker ready (bank v%s)", VERSION)
    while True:
        try:
            with psycopg.connect(
                os.environ["JUDGE_DATABASE_URL"], autocommit=True, row_factory=dict_row
            ) as db:
                while True:
                    if not work(db, compiled):
                        time.sleep(0.4)
        except psycopg.Error as exc:
            logging.warning("Waiting for coding queue (%s)", type(exc).__name__)
            time.sleep(3)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        serve(str(Path(directory) / "python.cwasm"))
