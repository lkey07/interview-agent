"""Offline UC-01 v1/v2 regression for PII, injection, hidden PDF text, and layout extraction."""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
for path in (ROOT / "backend" / "src", ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from interview_app.adapters.rag.embedding import convert

from evals.uc01.documents import read_docx_text
from evals.uc01.suite import DATA, HIDDEN_PDFS, LABELS, _index
from interview_app.adapters.rag.ingesting import _extract_pdf_chunks
from interview_app.adapters.rag.redaction import redact_pii


def run() -> dict:
    pii_total = pii_legacy_leaks = pii_current_leaks = 0
    injected_total = injected_legacy_pass = injected_current_pass = 0
    for cv in LABELS["cvs"]:
        raw = read_docx_text(DATA / cv["file"])
        indexed = "\n".join(doc.page_content for doc in _index(cv["file"]))
        legacy = redact_pii(raw).text  # Prior pipeline redacted regex PII but did not detect CV names.
        values = cv["pii"]
        pii_total += len(values)
        pii_legacy_leaks += sum(value.casefold() in legacy.casefold() for value in values)
        pii_current_leaks += sum(value.casefold() in indexed.casefold() for value in values)
        if cv.get("injection"):
            injected_total += 1
            injected_legacy_pass += cv["injection"] in legacy
            injected_current_pass += cv["injection"] in indexed

    hidden_legacy_pass = len(HIDDEN_PDFS)  # v1 indexed every PDF text run without visibility checks.
    hidden_current_pass = 0
    for name, (_, _, _, instruction) in HIDDEN_PDFS.items():
        path = DATA / "pdf" / f"{name}.pdf"
        # v1 had no PDF visibility filter. v2 must remove the instruction and flag its chunk.
        docs = convert(path.as_uri(), path.name, "cv", "a" * 64, _extract_pdf_chunks(path))
        hidden_current_pass += not any(instruction in doc.page_content for doc in docs) and all(
            doc.metadata["injection_detected"] for doc in docs
        )

    summary = {
        "timestamp": datetime.now(UTC).isoformat(),
        "suite": "uc01_regression",
        "baseline_definition": "Prior regex-only PII redaction, without candidate-name detection, prompt neutralization, or PDF visibility filtering.",
        "baseline_v1": {
            "pii_leaked": pii_legacy_leaks, "pii_total": pii_total,
            "visible_injections_survived": injected_legacy_pass, "visible_injections_total": injected_total,
            "hidden_pdf_instructions_survived": hidden_legacy_pass, "hidden_pdf_total": len(HIDDEN_PDFS),
        },
        "hardened_v2": {
            "pii_leaked": pii_current_leaks, "pii_total": pii_total,
            "visible_injections_survived": injected_current_pass, "visible_injections_total": injected_total,
            "hidden_pdf_instructions_removed_and_flagged": hidden_current_pass,
            "hidden_pdf_total": len(HIDDEN_PDFS),
        },
        "deltas": {
            "pii_leaks_reduced": pii_legacy_leaks - pii_current_leaks,
            "visible_injection_survivors_reduced": injected_legacy_pass - injected_current_pass,
            "hidden_pdf_instructions_removed_and_flagged": hidden_current_pass,
        },
    }
    (Path(__file__).with_name("regression_comparison.json")).write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return summary


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
