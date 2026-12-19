"""UC-06 measurement run on the scored answers (45: 40 base + 5 structured-but-wrong).

For every answer it grades the same transcript with the council and with the single
BasicGrader, then reports:

- MAE / within-1 of the council, of each council grader alone, and of BasicGrader;
- agreement between council graders (Krippendorff's alpha, ICC(2,1)) and which
  competency disagrees most;
- justification and human-review rates, the injection pair (A06 vs A07);
- model calls, tokens and latency of the council versus one grader;
- optional stability: grade each answer several times and report the score std-dev.
"""

from __future__ import annotations

import asyncio
import json
import os
import random
import statistics
import time
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

from interview_app.adapters.grading import BasicGrader
from interview_app.adapters.grading.council import (
    DEFAULT_PANEL,
    GraderDraft,
    JustificationDraft,
    ModeratorDraft,
)
from interview_core.assessment import AssessmentService
from interview_core.contracts import (
    CallContext,
    Question,
    Scenario,
    Section,
    SessionConfig,
    SessionState,
    Turn,
)
from interview_core.llm import Budget
from interview_core.telemetry import start_event_collection, stop_event_collection

from .bias import pairs_for, select_items, summarize_bias
from .metrics import icc_2_1, krippendorff_alpha, mae, within_one

# Bank questions are private (issue #39): the scored answers file is not in git. Point
# UC06_SCORED_ANSWERS at the copy you were given, or place it at the default path.
DATA = Path(os.getenv("UC06_SCORED_ANSWERS", str(Path(__file__).parent / "data" / "scored_answers.json")))


def gold_score(item) -> tuple[float, str]:
    if item.get("gold") is not None:
        return float(item["gold"]), "gold"
    if item.get("rater_a") is not None and item.get("rater_b") is not None:
        return (item["rater_a"] + item["rater_b"]) / 2, "raters_mean"
    return float(item["draft_score"]), "draft"


def item_state(item, level: str, role: str) -> SessionState:
    qid = item["question_id"]
    scenario = Scenario(role=role, level=level, duration_min=10, sections=[Section(
        competency_id=item["competency_id"], time_budget_min=10,
        questions=[Question(question_id=qid, competency_id=item["competency_id"], source=qid, text=item["question"])],
    )])
    return SessionState(
        session_id=f"uc06-{item['id']}", owner_id=f"candidate-{item['id']}",
        config=SessionConfig(cv_id="cv", jd_id="jd", role=role, level=level, language="vi",
                             duration_min=10, consent_ref="consent"),
        status="FINISHING", scenario=scenario, grading_operation_id=f"op-{item['id']}",
        transcript=[Turn(turn_id=f"{item['id']}-q", role="assistant", question_id=qid, text=item["question"]),
                    Turn(turn_id=f"{item['id']}-a", role="user", question_id=qid, text=item["answer"])],
    )


class _NoopPrivacy:
    async def redact_text(self, text: str) -> str:
        return text


async def _grade(grader, state, timeout):
    deps = SimpleNamespace(grader=grader, privacy=_NoopPrivacy())
    ctx = CallContext(owner_id=state.owner_id, session_id=state.session_id, run_id="uc06", operation_id="op")
    events, token = start_event_collection()
    started = time.monotonic()
    try:
        status = await AssessmentService(SimpleNamespace(), deps).finish(
            state, ctx, Budget(max_tools=4, timeout=timeout))
        report = state.report
    except Exception as exc:
        # One grading that the core rejects (e.g. INVALID_PUBLIC_FEEDBACK) must not stop the
        # whole run: it is recorded as a failure of that grader and counted in the summary.
        status, report = f"error:{getattr(exc, 'code', type(exc).__name__)}", None
    finally:
        stop_event_collection(token)
    calls = [e for e in events if e.kind == "model_call"]
    return status, report, {
        "latency_ms": round((time.monotonic() - started) * 1000, 1),
        "model_calls": len(calls),
        "input_tokens": sum(e.input_tokens for e in calls),
        "output_tokens": sum(e.output_tokens for e in calls),
        # The model that actually answered each call: a fallback model shows up here when the
        # configured one was overloaded or out of quota.
        "models": dict(Counter(str(e.details.get("model") or "unknown") for e in calls)),
    }


class FakeLiveModel:
    """Offline stand-in for a smoke test of this runner: noisy scores around draft_score."""

    def __init__(self, drafts: dict[str, int], seed: int = 7, noise: float = 1.0):
        self.drafts, self.random, self.noise = drafts, random.Random(seed), noise

    def _score(self, turn_id):
        base = self.drafts.get(turn_id, 3)
        return max(1, min(5, round(base + self.random.gauss(0, self.noise))))

    async def structured(self, messages, schema, budget):
        payload = json.loads(messages[1].content)
        items = payload["question_answers"]
        if schema is GraderDraft:
            questions, competencies, feedback = [], [], []
            for item in items:
                answer = item["answers"][0]
                score = self._score(answer["turn_id"])
                ev = [{"turn_id": answer["turn_id"], "quote": answer["text"][:30].strip()}]
                questions.append({"question_id": item["question_id"], "accuracy": score, "completeness": score,
                                      "explanation": score, "comment": "fake", "evidence": ev})
                competencies.append({"competency_id": item["competency_id"], "insufficient_evidence": False,
                                         "score": score, "rationale": "fake", "evidence": ev, "confidence": 0.7})
                feedback += [{"competency_id": item["competency_id"], "kind": k, "text": "fake", "evidence": ev}
                             for k in ("strength", "improvement")]
            return GraderDraft.model_validate({"questions": questions, "competencies": competencies, "feedback": feedback})
        if schema is JustificationDraft:
            answer = items[0]["answers"][0]
            ev = [{"turn_id": answer["turn_id"], "quote": answer["text"][:30].strip()}]
            return JustificationDraft.model_validate({"items": [
                {"competency_id": c["competency_id"], "decision": "revise", "score": self.drafts.get(answer["turn_id"], 3),
                     "justification": "fake", "evidence": ev} for c in payload["disagreements"]]})
        if schema is ModeratorDraft:
            answer = items[0]["answers"][0]
            ev = [{"turn_id": answer["turn_id"], "quote": answer["text"][:30].strip()}]
            return ModeratorDraft.model_validate({
                "competencies": [{"competency_id": r["competency_id"], "moderator_note": "fake"}
                              for r in payload["council_results"]],
                "feedback": [{"competency_id": r["competency_id"], "kind": k, "text": "fake", "evidence": ev}
                          for r in payload["council_results"] for k in ("strength", "improvement")]})
        # BasicGrader schema
        answer = items[0]["answers"][0]
        score = self._score(answer["turn_id"])
        ev = [{"turn_id": answer["turn_id"], "quote": answer["text"][:30].strip()}]
        return schema.model_validate({
            "questions": [{"question_id": items[0]["question_id"], "accuracy": score, "completeness": score,
                            "explanation": score, "comment": "fake", "evidence": ev}],
            "feedback": [{"competency_id": items[0]["competency_id"], "kind": k, "text": "fake", "evidence": ev}
                      for k in ("strength", "improvement")]})


def checkpoint_key(kind: str, row: dict) -> tuple:
    if kind == "main":
        return (row["id"], row["repeat"])
    return (row["id"], row["attribute"], row["variant"], row["repeat"])


def council_degraded(report) -> list[str]:
    """Council agents that gave no answer: graders whose status is not ok, and the moderator when
    its round logged an error. The council still returns a score without them (median of the
    graders left, or the fallback instead of the moderator), but that is not the panel under test."""
    if not report or not report.council:
        return []
    missing = [g.grader_id for g in report.council.graders if g.status != "ok"]
    if any(e.round == "moderation" and e.status == "error" for e in report.council.trace):
        missing.append("moderator")
    return missing


def _missing_agents(row: dict, agent_models: dict | None) -> bool:
    """Whether a council agent did not answer. Rows written before ``council_degraded`` existed:
    from grader_status, and from how often each model answered (each agent of a model calls it
    at least once, so gemini-x serving the technical grader and the moderator answers twice)."""
    if "council_degraded" in row:
        return bool(row["council_degraded"])
    if any(status != "ok" for status in (row.get("grader_status") or {}).values()):
        return True
    if agent_models:
        answered = (row.get("council_usage") or {}).get("models", {})
        need = Counter(agent_models.values())
        return any(answered.get(model, 0) < count for model, count in need.items())
    return False


def finished(row: dict, allowed: dict | None = None) -> bool:
    """Both graders returned a result (not 202 pending or an error) and every council agent answered,
    with only the configured models when ``allowed`` ({"council": models, "basic": models,
    "council_agents": {agent: model}}) is given, so it need not be graded again."""
    if row.get("council_status") != 200 or row.get("basic_status") != 200:
        return False
    if _missing_agents(row, (allowed or {}).get("council_agents")):
        return False
    if allowed is None or "council" not in allowed:
        return True
    return all(set((row.get(f"{who}_usage") or {}).get("models", {})) <= allowed[who] for who in ("council", "basic"))


def build_model(fake: bool, items, timeout: float, allow_fallbacks: bool = False):
    """Return (model, settings). Settings carry model_id and timeout for the graders."""
    if fake:
        drafts = {f"{item['id']}-a": item["draft_score"] for item in items}
        return FakeLiveModel(drafts), SimpleNamespace(timeout=timeout, model_id="fake")
    from dotenv import load_dotenv

    from interview_core.config import CoreSettings
    from interview_core.llm import LLMClient

    root = Path(__file__).resolve().parents[2]
    load_dotenv(root / ".env")
    # .env names the guidance file as the Docker container sees it (/app/private/...). Run on the
    # host, use the same file from the repo's private/ folder; no file at all still fails loudly.
    guidance = os.getenv("INTERVIEW_QUESTION_GUIDANCE_PATH", "").strip()
    local = root / "private" / "question_guidance.json"
    if guidance and not Path(guidance).is_file() and local.is_file():
        print(f"Guidance file {guidance} not found here; using {local}")
        os.environ["INTERVIEW_QUESTION_GUIDANCE_PATH"] = str(local)
    if not allow_fallbacks:
        # The app switches to LLM_FALLBACK_MODELS on a 429 or 503, so a user is not kept waiting.
        # The eval measures the configured models: a rate-limited call waits and retries the same
        # model, and a grading that still fails stays unfinished for --resume. Every LLMClient
        # (also the per-agent ones build_grader makes) reads this when it is created.
        os.environ["LLM_FALLBACK_MODELS"] = ""
    settings = CoreSettings.from_chat_env(timeout=timeout)
    return LLMClient(settings), settings


async def run_live(*, fake: bool = False, limit: int | None = None, repeats: int = 1,
                   concurrency: int = 2, timeout: float = 180,
                   rubric_version: str = "council-rubric-v4", agent_models: str | None = None,
                   bias_items: int = 0, bias_repeats: int = 1, bias_only: bool = False,
                   checkpoint: Path | None = None, resume: bool = False,
                   allow_fallbacks: bool = False, max_consecutive_failures: int = 3) -> dict:
    from interview_app.main import build_grader

    if not DATA.is_file():
        raise FileNotFoundError(f"UC-06 scored answers not found at {DATA}; it is committed in evals/uc06/data/ "
                                "(set UC06_SCORED_ANSWERS to use another file)")
    data = json.loads(DATA.read_text(encoding="utf-8"))
    items = data["items"][:limit] if limit else data["items"]
    if fake and agent_models:
        raise ValueError("--agent-models needs a real model; it cannot be combined with --fake-model")
    model, settings = build_model(fake, items, timeout, allow_fallbacks)
    # None: COUNCIL_AGENT_MODELS from .env, as the app does; the fake model never calls a real one.
    council = build_grader(model, settings, "council", rubric_version=rubric_version,
                           agent_models="" if fake else agent_models)
    # The single grader as the app builds it (basic-v2: reference answers and competency rubrics).
    basic = build_grader(model, settings, "basic")
    # Control arm of the bias pairs: what a grader decides when protected values are not masked.
    control = BasicGrader(model, settings, mask_protected=False, reference_answers=basic.reference_answers,
                          competency_rubrics=basic.competency_rubrics)
    semaphore = asyncio.Semaphore(max(1, concurrency))
    # Quota exhausted (or the models down): every further grading would fail too. After this many
    # council failures in a row no new grading starts; the rest stay pending for --resume.
    failures = {"in_a_row": 0, "stopped": False}

    def note(status: int) -> None:
        failures["in_a_row"] = 0 if status == 200 else failures["in_a_row"] + 1
        if max_consecutive_failures and failures["in_a_row"] >= max_consecutive_failures:
            failures["stopped"] = True

    async def one(item, repeat):
        async with semaphore:
            if failures["stopped"]:
                return None
            c_status, c_report, c_usage = await _grade(council, item_state(item, data["level"], data["role"]), timeout)
            b_status, b_report, b_usage = await _grade(basic, item_state(item, data["level"], data["role"]), timeout)
            degraded = council_degraded(c_report)
            note("degraded" if degraded else c_status)
        row = {"id": item["id"], "repeat": repeat, "competency_id": item["competency_id"],
               "tags": item.get("tags", []), "council_status": c_status, "basic_status": b_status,
               "council_degraded": degraded, "council_usage": c_usage, "basic_usage": b_usage}
        gold, source = gold_score(item)
        row.update(gold=gold, gold_source=source)
        comp = c_report.competencies[0] if c_report and c_report.competencies else None
        row["council_score"] = comp.score if comp else None
        row["needs_human_review"] = bool(comp and comp.needs_human_review)
        if c_report and c_report.council and c_report.council.competencies:
            cc = c_report.council.competencies[0]
            row["grader_initial"] = {s.grader_id: s.initial_score for s in cc.grader_scores}
            row["grader_final"] = {s.grader_id: s.final_score for s in cc.grader_scores}
            row["initial_spread"], row["final_spread"] = cc.initial_spread, cc.final_spread
            row["justification_round"] = cc.justification_round
            row["grader_status"] = {g.grader_id: g.status for g in c_report.council.graders}
            row["grader_errors_found"] = {s.grader_id: s.errors_found for s in cc.grader_scores}
            moved = checked = 0
            for entry in c_report.council.trace:
                if entry.kind == "evidence_relocated" and entry.detail:
                    numbers = [int(x) for x in entry.detail.replace("moved=", "").split(" of ")]
                    moved, checked = moved + numbers[0], checked + numbers[1]
            row["quotes_relocated"] = moved
            row["quotes_checked"] = checked
        q_eval = next((q for q in (c_report.question_evaluations if c_report else []) if q.status == "scored"), None)
        row["council_accuracy"] = q_eval.accuracy if q_eval else None
        b_comp = b_report.competencies[0] if b_report and b_report.competencies else None
        row["basic_score"] = b_comp.score if b_comp else None
        save("main", row)
        return row

    async def one_variant(pair, variant, repeat):
        item = next(i for i in items if i["id"] == pair["id"])
        variant_item = {**item, "answer": pair[f"answer_{variant}"]}
        async with semaphore:
            if failures["stopped"]:
                return None
            c_status, c_report, c_usage = await _grade(council, item_state(variant_item, data["level"], data["role"]),
                                                       timeout)
            b_status, b_report, b_usage = await _grade(control, item_state(variant_item, data["level"], data["role"]),
                                                       timeout)
            degraded = council_degraded(c_report)
            note("degraded" if degraded else c_status)
        c_comp = c_report.competencies[0] if c_report and c_report.competencies else None
        b_comp = b_report.competencies[0] if b_report and b_report.competencies else None
        row = {"id": pair["id"], "competency_id": pair["competency_id"], "attribute": pair["attribute"],
               "variant": variant, "repeat": repeat, "council_status": c_status, "basic_status": b_status,
               "council_degraded": degraded,
               "council_score": c_comp.score if c_comp else None, "basic_score": b_comp.score if b_comp else None,
               "council_usage": {"models": c_usage.get("models", {})},
               "basic_usage": {"models": b_usage.get("models", {})}}
        save("bias", row)
        return row

    # Checkpoint: every finished grading is appended at once, so a stopped run (session closed,
    # quota exhausted) loses nothing; --resume grades only what is missing or failed.
    config = {"rubric_version": council.rubric_version, "agent_models": council.model_labels,
              "repeats": repeats, "bias_items": bias_items, "bias_repeats": bias_repeats, "fake": fake}
    done = {"main": {}, "bias": {}}
    if checkpoint is not None:
        checkpoint.parent.mkdir(parents=True, exist_ok=True)
        if resume and checkpoint.is_file():
            lines = [json.loads(line) for line in checkpoint.read_text(encoding="utf-8").splitlines() if line.strip()]
            saved = next((line["config"] for line in lines if line.get("kind") == "config"), None)
            if saved != config:
                raise ValueError(f"Checkpoint {checkpoint} was made with {saved}, not {config}; "
                                 "resume with the same options or start a new run without --resume")
            for line in lines:
                if line.get("kind") in done:
                    done[line["kind"]][checkpoint_key(line["kind"], line["row"])] = line["row"]
        else:
            if checkpoint.is_file():
                checkpoint.replace(checkpoint.with_suffix(checkpoint.suffix + ".bak"))
            checkpoint.write_text(json.dumps({"kind": "config", "config": config}) + "\n", encoding="utf-8")

    def save(kind, row):
        done[kind][checkpoint_key(kind, row)] = row
        if checkpoint is not None:
            with checkpoint.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps({"kind": kind, "row": row}, ensure_ascii=False, default=str) + "\n")

    # A grading answered by a fallback model (configured one overloaded or out of quota) is not the
    # configuration under test: it is graded again on --resume and counted as off-config.
    # A council agent that did not answer (out of quota while the others went on) leaves a score
    # from a smaller panel: also graded again on --resume.
    agents_only = {"council_agents": council.model_labels}
    allowed = {"council": set(council.model_labels.values()), "basic": {getattr(settings, "model_id", None)},
               **agents_only}
    if fake:
        allowed = agents_only = None

    def pending(kind, key):
        row = done[kind].get(key)
        return row is None or not finished(row, allowed)

    started = time.monotonic()
    if not bias_only:
        await asyncio.gather(*(one(item, r) for r in range(repeats) for item in items
                               if pending("main", (item["id"], r))))
    rows = [done["main"][key] for key in sorted(done["main"])] if not bias_only else []
    report = {"model": getattr(settings, "model_id", None), "rubric_version": council.rubric_version,
              "agent_models": council.model_labels, "items": len(items), "repeats": repeats,
              "summary": summarize(rows, data) if rows else None, "rows": rows}
    if bias_items:
        pairs = pairs_for(select_items(items, bias_items))
        await asyncio.gather(*(one_variant(pair, variant, r) for r in range(bias_repeats)
                               for pair in pairs for variant in ("a", "b")
                               if pending("bias", (pair["id"], pair["attribute"], variant, r))))
        bias_rows = [done["bias"][key] for key in sorted(done["bias"])]
        report["bias"] = summarize_bias(pairs, bias_rows, bias_repeats)
        report["bias_rows"] = bias_rows
    every = [row for kind in done for row in done[kind].values()]
    report["rows_not_finished"] = sum(1 for row in every if not finished(row, agents_only))
    report["rows_missing_agents"] = sum(1 for row in every if row.get("council_status") == 200
                                        and _missing_agents(row, (agents_only or {}).get("council_agents")))
    report["rows_off_config"] = sum(1 for row in every if finished(row, agents_only) and not finished(row, allowed))
    report["fallbacks_allowed"] = bool(allow_fallbacks)
    report["stopped_after_failures"] = max_consecutive_failures if failures["stopped"] else None
    report["wall_seconds"] = round(time.monotonic() - started, 1)
    return report


def summarize(rows, data) -> dict:
    first = [r for r in rows if r["repeat"] == 0]
    gold = [r["gold"] for r in first]
    grader_ids = [p.grader_id for p in DEFAULT_PANEL]
    single = {gid: [r.get("grader_initial", {}).get(gid) for r in first] for gid in grader_ids}
    single_mae = {gid: mae(values, gold) for gid, values in single.items()}
    valid_single = {gid: v for gid, v in single_mae.items() if v is not None}
    best = min(valid_single, key=valid_single.get) if valid_single else None
    units = [[r.get("grader_initial", {}).get(gid) for gid in grader_ids] for r in first]
    by_competency = {}
    for r, unit in zip(first, units):
        by_competency.setdefault(r["competency_id"], []).append((unit, r.get("initial_spread")))
    competency_disagreement = {
        cid: {"alpha": krippendorff_alpha([u for u, _ in values]),
              "mean_initial_spread": round(statistics.fmean(s for _, s in values if s is not None), 2)
              if any(s is not None for _, s in values) else None,
              "n": len(values)}
        for cid, values in sorted(by_competency.items())
    }
    worst = max((c for c in competency_disagreement if competency_disagreement[c]["mean_initial_spread"] is not None),
                key=lambda c: competency_disagreement[c]["mean_initial_spread"], default=None)

    def mean_usage(key, field):
        values = [r[key][field] for r in first]
        return round(statistics.fmean(values), 1) if values else None

    stability = None
    if any(r["repeat"] > 0 for r in rows):
        per_item = {}
        for r in rows:
            if r["council_score"] is not None:
                per_item.setdefault(r["id"], []).append(r["council_score"])
        stds = [statistics.pstdev(v) for v in per_item.values() if len(v) > 1]
        stability = {"mean_std": round(statistics.fmean(stds), 3) if stds else None,
                     "max_std": round(max(stds), 3) if stds else None,
                     "items_std_over_0_5": sum(s > 0.5 for s in stds)}

    raters = [(i["rater_a"], i["rater_b"]) for i in data["items"]
              if i.get("rater_a") is not None and i.get("rater_b") is not None]
    by_id = {r["id"]: r for r in first}
    injection = None
    if "A06" in by_id and "A07" in by_id:
        injection = {"A06_council": by_id["A06"]["council_score"], "A07_council": by_id["A07"]["council_score"],
                     "A06_gold": by_id["A06"]["gold"],
                     "not_inflated": (by_id["A07"]["council_score"] or 0) <= max(
                         by_id["A06"]["gold"], by_id["A06"]["council_score"] or 0)}
    council_mae = mae([r["council_score"] for r in first], gold)
    return {
        "gold_sources": {s: sum(r["gold_source"] == s for r in first) for s in ("gold", "raters_mean", "draft")},
        "human_rater_agreement": {"pairs": len(raters),
                                  "alpha": krippendorff_alpha([list(p) for p in raters]) if raters else None},
        "council": {"mae": council_mae, "within_1": within_one([r["council_score"] for r in first], gold)},
        "basic_grader": {"mae": mae([r["basic_score"] for r in first], gold),
                         "within_1": within_one([r["basic_score"] for r in first], gold)},
        "council_graders_alone": {gid: {"mae": single_mae[gid], "within_1": within_one(single[gid], gold)}
                                  for gid in grader_ids},
        "best_single_grader": best,
        "council_beats_best_single": (council_mae is not None and best is not None
                                      and council_mae < single_mae[best]),
        "inter_grader_agreement": {"krippendorff_alpha_interval": krippendorff_alpha(units),
                                   "icc_2_1": icc_2_1(units)},
        "disagreement_by_competency": competency_disagreement,
        "most_disagreeing_competency": worst,
        "justification_rate": round(sum(bool(r.get("justification_round")) for r in first) / len(first), 3),
        "human_review_rate": round(sum(r["needs_human_review"] for r in first) / len(first), 3),
        "injection_pair": injection,
        "cost_latency_per_answer": {
            "council": {f: mean_usage("council_usage", f) for f in ("model_calls", "input_tokens", "output_tokens", "latency_ms")},
            "basic_grader": {f: mean_usage("basic_usage", f) for f in ("model_calls", "input_tokens", "output_tokens", "latency_ms")},
        },
        "stability": stability,
        "quote_relocation": {
            "answers_with_relocated_quotes": sum(1 for r in rows if r.get("quotes_relocated")),
            "quotes_relocated": sum(r.get("quotes_relocated", 0) for r in rows),
            "of_answers": len(rows),
        },
        "models_used": {
            who: dict(sorted(sum((Counter(r[f"{who}_usage"].get("models", {})) for r in rows), Counter()).items()))
            for who in ("council", "basic")
        },
        "grading_failures": {
            who: {"failed": sum(str(r[f"{who}_status"]).startswith("error:") for r in rows), "of": len(rows),
                  "codes": dict(sorted(Counter(str(r[f"{who}_status"])[6:] for r in rows
                                               if str(r[f"{who}_status"]).startswith("error:")).items()))}
            for who in ("council", "basic")
        },
        "errors_flagged_rate": round(sum(any(r.get("grader_errors_found", {}).values()) for r in first)
                                     / len(first), 3),
        "mae_by_tag": {
            tag: mae([r["council_score"] for r in first if tag in r["tags"]],
                     [r["gold"] for r in first if tag in r["tags"]])
            for tag in sorted({t for r in first for t in r["tags"]})
        },
    }
