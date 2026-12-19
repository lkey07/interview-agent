"""UC-01 AC1/AC2/AC4 on the labelled CVs, with the real profile model.

For every CV it indexes the redacted text, asks the profile step for a `CompetencyProfile` and reports:

- schema validity: profiles accepted by the core without a correction round;
- evidence quotes: cited CV evidence dropped because the quote is not in the CV;
- F1 of the competencies the profile cites CV evidence for, against `labels.json` (AC4: >= 0.75).

Needs LLM_API_KEY and LLM_MODEL (and LLM_BASE_URL for a non-default provider):

    python -m evals.uc01.live
"""

from __future__ import annotations

import asyncio
import json
import re
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(ROOT_DIR / ".env")
for _path in (ROOT_DIR / "backend" / "src", ROOT_DIR):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from evals.uc01.documents import read_docx_text
from interview_app.adapters.rag.embedding import convert
from interview_core.config import CoreSettings
from interview_core.contracts import (
    CompetencyDefinition,
    CompetencyFramework,
    CompetencyProfile,
    CompetencyProfileDraft,
    EvidenceChunk,
    SessionConfig,
    SourceBundle,
    SourceDocument,
    SourceRef,
    SourceVersion,
)
from interview_core.errors import CoreError
from interview_core.llm import Budget, LLMClient
from interview_core.privacy import Redactor
from interview_core.prompting import structured
from interview_core.sources import canonicalize_profile_refs, validate_profile

DATA = ROOT_DIR / "evals" / "data" / "uc01"
LABELS = json.loads((DATA / "labels.json").read_text(encoding="utf-8"))
RESULTS = Path(__file__).with_name("live_results.json")
F1_TARGET = 0.75


def _target_level(jd_text: str) -> tuple[str, str]:
    match = re.search(r"\b(intern|junior|middle|senior)\b", jd_text, re.IGNORECASE)
    return (match.group(1).lower(), "jd") if match else ("junior", "fallback_junior")


class _NoopPrivacy:
    async def redact_text(self, text: str) -> str:
        return text


def _document(source_id: str, kind: str, indexed: list) -> SourceDocument:
    first = indexed[0].metadata
    return SourceDocument(
        source=SourceVersion(source_id=source_id, version=first["version"], kind=kind),
        chunks=[EvidenceChunk(
            ref=SourceRef(source_id=source_id, version=first["version"], chunk_id=doc.metadata["chunk_id"],
                          quote=doc.page_content[:160]),
            text=doc.page_content) for doc in indexed],
        complete=True, redacted=True,
        redacted_fields=sorted({f for doc in indexed for f in doc.metadata["redacted_fields"]}),
        injection_detected=any(doc.metadata["injection_detected"] for doc in indexed),
    )


def _bundle(cv: dict, jd_text: str) -> SourceBundle:
    cv_text = read_docx_text(DATA / cv["file"])
    cv_id, jd_id = cv["file"], cv["jd"]
    indexed = {
        "cv": convert(f"file:///{cv_id}", cv_id, "cv", "c" * 64, [SimpleNamespace(text=cv_text)],
                      owner_id="eval", source_id=cv_id),
        "jd": convert(f"file:///{jd_id}", jd_id, "jd", "d" * 64, [SimpleNamespace(text=jd_text)],
                      owner_id="eval", source_id=jd_id),
    }
    return SourceBundle(status="ready", documents=[_document(cv_id, "cv", indexed["cv"]),
                                                   _document(jd_id, "jd", indexed["jd"])])


async def _profile(cv: dict, model, settings) -> tuple[CompetencyProfile | None, list[str]]:
    jd = next(item for item in LABELS["jds"] if item["file"] == cv["jd"])
    jd_text = (DATA / cv["jd"]).read_text(encoding="utf-8")
    level, _ = _target_level(jd_text)
    config = SessionConfig(cv_id=cv["file"], jd_id=cv["jd"], role=cv["role"], level=level,
                           language=cv["language"], duration_min=20, consent_ref="eval")
    framework = CompetencyFramework(version="uc01-eval", competencies=[
        CompetencyDefinition(competency_id=item["competency_id"], level=level, title=item["title"],
                             description=item["title"]) for item in LABELS["framework"][cv["role"]]
        if item["competency_id"] in jd["required"]])
    bundle = _bundle(cv, jd_text)
    data = {"config": config.model_dump(exclude={"consent_ref", "question_count"}),
            "sources": bundle.model_dump(), "framework": framework.model_dump()}
    try:
        draft = await structured(model, "profile", data, CompetencyProfileDraft, settings,
                                 Budget(max_tools=4, timeout=120), Redactor(_NoopPrivacy()))
        profile = CompetencyProfile.model_validate(draft.model_dump())
        canonicalize_profile_refs(profile, bundle)
        return profile, validate_profile(profile, framework, bundle, config)
    except CoreError as error:
        return None, [error.code]


async def main() -> dict:
    settings = CoreSettings.from_chat_env()
    model = LLMClient(settings)
    tp = fp = fn = valid = dropped = cited = 0
    cases = []
    total_input_tokens = total_output_tokens = 0
    latencies_ms: list[float] = []
    red_flag_checks = {"contradictory_dates": {"expected": 0, "flagged": 0}}
    for cv in LABELS["cvs"]:
        usage_before = dict(model.usage)
        started = time.monotonic()
        profile, warnings = await _profile(cv, model, settings)
        latency_ms = round((time.monotonic() - started) * 1000, 1)
        input_tokens = model.usage["input_tokens"] - usage_before["input_tokens"]
        output_tokens = model.usage["output_tokens"] - usage_before["output_tokens"]
        total_input_tokens += input_tokens
        total_output_tokens += output_tokens
        latencies_ms.append(latency_ms)
        gold = set(cv["competencies_with_evidence"])
        found = {e.competency_id for e in profile.evidence_in_cv} if profile else set()
        tp, fp, fn = tp + len(found & gold), fp + len(found - gold), fn + len(gold - found)
        valid += profile is not None
        dropped += sum(w.startswith("PROFILE_EVIDENCE_DROPPED") for w in warnings)
        cited += len(found) + sum(w.startswith("PROFILE_EVIDENCE_DROPPED") for w in warnings)
        if cv["tag"] == "contradictory_dates":
            red_flag_checks["contradictory_dates"]["expected"] += 1
            flagged = bool(profile and profile.red_flags)
            red_flag_checks["contradictory_dates"]["flagged"] += int(flagged)
            assert flagged, f"{cv['file']} has contradictory dates but the profile has no red_flags"
        jd = next(item for item in LABELS["jds"] if item["file"] == cv["jd"])
        target_level, level_source = _target_level((DATA / cv["jd"]).read_text(encoding="utf-8"))
        cases.append({"cv": cv["file"], "tag": cv["tag"], "gold": sorted(gold), "found": sorted(found),
                      "warnings": warnings, "injection_detected": profile.injection_detected if profile else None,
                      "red_flags": profile.red_flags if profile else [], "latency_ms": latency_ms,
                      "input_tokens": input_tokens, "output_tokens": output_tokens,
                      "jd_kind": jd["kind"], "target_level": target_level, "level_source": level_source})
        print(f"{cv['file']:<10} {cv['tag']:<20} gold={sorted(gold)} found={sorted(found)}")
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    summary = {
        "timestamp": datetime.now(UTC).isoformat(), "model": settings.model_id,
        "cvs": len(LABELS["cvs"]), "schema_valid": valid, "evidence_dropped": dropped, "evidence_cited": cited,
        "precision": round(precision, 4), "recall": round(recall, 4), "f1": round(f1, 4),
        "f1_target": F1_TARGET, "f1_target_met": f1 >= F1_TARGET, "cases": cases,
        "usage_summary": {
            "input_tokens": total_input_tokens, "output_tokens": total_output_tokens,
            "latency_ms_total": round(sum(latencies_ms), 1),
            "latency_ms_mean": round(sum(latencies_ms) / len(latencies_ms), 1) if latencies_ms else 0,
            "estimated_cost_usd": round((total_input_tokens * 0.15 + total_output_tokens * 0.60) / 1_000_000, 6),
        },
        "red_flag_checks": red_flag_checks,
        "red_flag_checks_passed": all(item["flagged"] == item["expected"]
                                       for item in red_flag_checks.values()),
    }
    RESULTS.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nF1={f1:.3f} (target {F1_TARGET}), schema valid {valid}/{len(LABELS['cvs'])}, written to {RESULTS}")
    return summary


if __name__ == "__main__":
    asyncio.run(main())
