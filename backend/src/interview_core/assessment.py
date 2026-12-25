import asyncio
import hashlib
import json
import statistics
from types import SimpleNamespace

from .answer_check import open_doubts
from .answer_parts import check_parts
from .answers import (
    answers_question,
    dont_know_only_competencies,
    is_skip_turn,
)
from .contracts import (
    CompetencyScore,
    FeedbackReport,
    FeedbackRequest,
    FinalConclusion,
    GradeQuestion,
    GradeRequest,
    GradingOutcome,
    JobRequirement,
    JobTarget,
    MemorySessionRecord,
    PublicScore,
    QuestionEvaluation,
    Turn,
)
from .design_grading import grade_design
from .errors import CoreError
from .fact_checking import check_facts
from .job_lines import is_job_line
from .live_grading import grade_live
from .llm import external
from .memory_guard import iso_from_timestamp, merge_session_into_memory
from .practice import with_hint_penalty
from .privacy import Redactor
from .stories import check_stories, own_story
from .story_topics import is_story_topic, story_signals
from .telemetry import record_error, span
from .told import what_was_told


def _unique_phrases(items) -> list[str]:
    seen, out = set(), []
    for raw in items:
        text = ' '.join(str(raw).split())[:300]
        key = text.casefold()
        if text and key not in seen:
            seen.add(key)
            out.append(text)
    return out


def pick_council_signals(item, *, max_distance: int = 1) -> tuple[list[str], list[str]]:
    """Choose competency signals aligned with the council's final score without repeating wordings.

    Prefers the closest grader within ``max_distance`` that reported explicit signals; if none did,
    derives covered/missing signals from the closest grader's rubric-v3/v4 ``key_points``, and only
    falls back to a more distant grader's explicit signals as a last resort.
    """
    if item.final_score is None:
        return [], []
    ranked = sorted(
        (s for s in item.grader_scores if s.final_score is not None),
        key=lambda s: abs(s.final_score - item.final_score),
    )
    for score in ranked:
        if abs(score.final_score - item.final_score) <= max_distance and (
            score.signals_found or score.signals_missing
        ):
            return list(score.signals_found), list(score.signals_missing)
    for score in ranked:
        if score.key_points:
            found = _unique_phrases(kp.point for kp in score.key_points if kp.coverage == 'covered')
            missing = _unique_phrases(kp.point for kp in score.key_points if kp.coverage == 'missing')
            if found or missing:
                return found[:8], missing[:8]
    for score in ranked:
        if score.signals_found or score.signals_missing:
            return list(score.signals_found), list(score.signals_missing)
    return [], []


def backfill_competency_signals(competencies, council):
    """Fill missing top-level signals and confidence on saved reports from stored council data."""
    if not council or not getattr(council, 'competencies', None):
        return competencies
    by_cid = {item.competency_id: item for item in council.competencies}
    updated = []
    for score in competencies:
        if score.status == 'scored':
            council_item = by_cid.get(score.competency_id)
            if council_item is not None:
                patch = {}
                if not score.signals_found and not score.signals_missing:
                    found, missing = pick_council_signals(council_item)
                    if found or missing:
                        patch['signals_found'] = found
                        patch['signals_missing'] = missing
                if score.confidence == 0:
                    confs = [s.confidence for s in council_item.grader_scores if s.final_score is not None]
                    if confs:
                        agreement = 1 - (council_item.final_spread or 0) / 4
                        patch['confidence'] = round(statistics.fmean(confs) * agreement, 2)
                if patch:
                    score = score.model_copy(update=patch)
        updated.append(score)
    return updated


def grading_id(state):
    snapshot = {'session': state.session_id, 'scenario': state.scenario.model_dump(),
                    'transcript': [t.model_dump() for t in state.transcript]}
    return hashlib.sha256(json.dumps(snapshot, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def build_final_conclusion(competencies, feedback):
    """Build a conclusion from validated scores and answer-backed feedback."""
    scored = sorted(
        (item for item in competencies if item.status == 'scored' and item.score is not None),
        key=lambda item: item.competency_id,
    )
    unavailable_count = sum(item.status == 'unavailable' for item in competencies)
    insufficient_count = sum(item.status == 'insufficient_evidence' for item in competencies)
    status = ('scored' if scored else
              'unavailable' if unavailable_count else 'insufficient_evidence')
    strongest = max(scored, key=lambda item: item.score) if scored else None
    lowest = min((item.score for item in scored), default=None)
    strength = next((item for item in feedback if strongest is not None
                     and item.competency_id == strongest.competency_id
                     and item.kind == 'strength'), None)
    # Of several equally low ones the first with something to improve: a full score may have nothing.
    improvement = next((item for score in scored if score.score == lowest for item in feedback
                        if item.competency_id == score.competency_id and item.kind == 'improvement'), None)
    return FinalConclusion(
        status=status,
        scored_count=len(scored),
        total_count=len(competencies),
        insufficient_evidence_count=insufficient_count,
        unavailable_count=unavailable_count,
        average_score=round(sum(item.score for item in scored) / len(scored), 1) if scored else None,
        strength=strength,
        improvement=improvement,
    )


def final_conclusion(conclusion, language):
    """Keep the existing text summary for older report consumers."""
    if conclusion.status == 'unavailable':
        return ('Chưa thể đưa ra kết luận cuối phiên vì grader không khả dụng.'
                if language == 'vi' else
                'A final conclusion is unavailable because grading is unavailable.')
    if conclusion.status == 'insufficient_evidence':
        return ('Chưa đủ dữ liệu để kết luận vì chưa có câu trả lời được chấm.'
                if language == 'vi' else
                'There is insufficient evidence for a final conclusion because no answer was scored.')

    average = f'{conclusion.average_score:.1f}'
    displayed_average = average.replace('.', ',') if language == 'vi' else average
    unscored = conclusion.total_count - conclusion.scored_count
    if language == 'vi':
        parts = [(f'Đã chấm {conclusion.scored_count}/{conclusion.total_count} năng lực; '
                  f'điểm trung bình trên các năng lực này là {displayed_average}/5.')]
        if unscored:
            parts.append(f'{unscored} năng lực còn lại chưa đủ dữ liệu hoặc chưa thể chấm.')
    else:
        parts = [(f'Scored {conclusion.scored_count}/{conclusion.total_count} competencies; '
                  f'the average across scored competencies is {displayed_average}/5.')]
        if unscored:
            noun = 'competency' if unscored == 1 else 'competencies'
            verb = 'lacks' if unscored == 1 else 'lack'
            parts.append(f'The remaining {unscored} {noun} {verb} sufficient evidence or grading.')
    if conclusion.strength:
        parts.append(('Điểm làm tốt: ' if language == 'vi' else 'Strength: ')
                     + conclusion.strength.text)
    if conclusion.improvement:
        parts.append(('Ưu tiên cải thiện: ' if language == 'vi' else 'Priority for improvement: ')
                     + conclusion.improvement.text)
    return ' '.join(parts)


def validate_grades(outcome, request, answered_ids, answered_question_ids, no_strength_ids=frozenset()):
    ids = [s.competency_id for s in outcome.scores]
    if len(ids) != len(set(ids)) or set(ids) != answered_ids:
        raise CoreError('INVALID_GRADING_COVERAGE', status=502)
    canonical = {t.turn_id: t for t in request.transcript
                 if answers_question(t) and t.text.strip()}
    question_competencies = {q.question_id: q.competency_id for q in request.questions}
    evaluations = outcome.question_evaluations
    evaluation_ids = [item.question_id for item in evaluations]
    if len(evaluation_ids) != len(set(evaluation_ids)) or set(evaluation_ids) != set(question_competencies):
        raise CoreError('INVALID_QUESTION_GRADING_COVERAGE', status=502)
    for item in evaluations:
        if question_competencies.get(item.question_id) != item.competency_id:
            raise CoreError('INVALID_QUESTION_GRADING_COVERAGE', status=502)
        if item.status == 'scored' and item.question_id not in answered_question_ids:
            raise CoreError('INVALID_QUESTION_GRADING_EVIDENCE', status=502)
        if item.status != 'scored' and item.question_id in answered_question_ids:
            raise CoreError('INVALID_QUESTION_GRADING_EVIDENCE', status=502)
        for evidence in item.evidence:
            turn = canonical.get(evidence.turn_id)
            if (not turn or evidence.quote not in turn.text
                    or turn.question_id != item.question_id):
                raise CoreError('INVALID_QUESTION_GRADING_EVIDENCE', status=502)
    for score in outcome.scores:
        for evidence in score.evidence:
            turn = canonical.get(evidence.turn_id)
            if not turn or evidence.quote not in turn.text or question_competencies.get(turn.question_id) != score.competency_id:
                raise CoreError('INVALID_GRADING_EVIDENCE', status=502)
    feedback_keys = [(item.competency_id, item.kind) for item in outcome.public_feedback]
    # Feedback may be missing for a topic (its score still stands), but never doubled or invented praise.
    if len(feedback_keys) != len(set(feedback_keys)) or any((cid, 'strength') in feedback_keys for cid in no_strength_ids):
        raise CoreError('INVALID_PUBLIC_FEEDBACK', status=502)
    for item in outcome.public_feedback:
        if item.competency_id not in answered_ids or not item.evidence:
            raise CoreError('INVALID_PUBLIC_FEEDBACK', status=502)
        for e in item.evidence:
            turn = canonical.get(e.turn_id)
            if not turn or e.quote not in turn.text or question_competencies.get(turn.question_id) != item.competency_id:
                raise CoreError('INVALID_PUBLIC_FEEDBACK', status=502)


def _job_target(state, when: str) -> JobTarget | None:
    """The job description of this session, as long-term memory keeps it for the readiness map."""
    if state.profile is None or not (state.profile.required_competencies or state.profile.other_requirements):
        return None
    return JobTarget(
        jd_id=state.config.jd_id,
        role=state.config.role,
        level=state.config.level,
        requirements=[
            JobRequirement(
                competency_id=item.competency_id,
                weight=item.weight,
                title=state.scenario_topics.get(item.competency_id, '') if is_job_line(item.competency_id) else '',
                quote=item.source_ref.quote[:300],
                more_quotes=[other.quote[:300] for other in state.profile.other_requirements
                             if other.competency_id == item.competency_id],
            )
            for item in state.profile.required_competencies
        ],
        uncovered=[other.quote[:300] for other in state.profile.other_requirements if other.competency_id is None],
        last_practiced=when,
    )


def grade_questions(state) -> list[GradeQuestion]:
    """The questions of an interview as the graders get them."""
    code = {chunk.ref.chunk_id: chunk.text for chunk in state.chunks if chunk.ref.chunk_id in state.code_findings}
    questions = [GradeQuestion(question_id=q.question_id,
        bank_question_id=q.based_on if q.source == 'generated' else q.source, based_on=q.based_on,
        competency_id=q.competency_id, text=q.text, type=q.type,
        code=next((code[ref.chunk_id] for ref in q.source_refs if ref.chunk_id in code), None),
        expected_signals=(story_signals(q.competency_id, state.config.language) if is_story_topic(q.competency_id)
                          else state.recheck_points.get(q.recheck) or state.answer_points.get(q.question_id, [])))
        for q in state.questions]
    for question in questions:
        if question.code or question.expected_signals:
            # Its bank anchor only fixed the competency and level; that reference answer is about another question.
            question.bank_question_id = question.based_on = None
    return questions


async def grade_again(state, question_id: str, answer: Turn, ctx, budget, settings, dependencies) -> QuestionEvaluation:
    """Grade a new answer to one question the way the interview was graded, without changing its report.

    The question is graded alone, so the score compares with the question's own evaluation, not with
    its competency. Unanswered parts are looked for as in the interview; facts are not checked again.
    """
    question = next(q for q in grade_questions(state) if q.question_id == question_id)
    asked = next((t for t in state.transcript if t.role == 'assistant' and t.question_id == question_id), None)
    transcript = [asked or Turn(turn_id=f'{answer.turn_id}-q', role='assistant', question_id=question_id,
                                text=question.text), answer]
    redactor = Redactor(dependencies.privacy)
    # Its own story_parts: what was told in the interview says nothing about this answer.
    alone = SimpleNamespace(transcript=transcript, config=state.config, story_parts={})
    check = check_stories if state.config.kind == 'behavioral' else check_parts
    coverage = await check(alone, [question], settings, dependencies)
    request = GradeRequest(questions=[question], competency_ids=[question.competency_id], transcript=transcript,
                           language=state.config.language, kind=state.config.kind, role=state.config.role,
                           level=state.config.level, competency_descriptions=state.scenario_topics,
                           part_coverage=coverage)
    request = GradeRequest.model_validate(await redactor.structure(request.model_dump()))
    async with span('tool_call', 'grade_answer_again'):
        outcome = GradingOutcome.model_validate(await external(dependencies.grader.grade(ctx, request), budget))
    evaluation = next((item for item in outcome.question_evaluations if item.question_id == question_id), None)
    if outcome.status != 'ready' or evaluation is None or evaluation.status != 'scored':
        raise CoreError('GRADING_UNAVAILABLE', status=503, retryable=True)
    return QuestionEvaluation.model_validate(await redactor.structure(evaluation.model_dump()))


class AssessmentService:
    def __init__(self, settings, dependencies):
        self.settings, self.d = settings, dependencies

    async def finish(self, state, ctx, budget):
        if state.live is not None or state.design is not None:
            return await self._finish_problem(state, ctx, budget)
        # What to learn from the answers and what to remember of them need only the scores, so both are
        # written while the council still words its summary.
        scored = asyncio.get_running_loop().create_future()
        writing = asyncio.create_task(self._write(state, scored, ctx, budget))
        try:
            return await self._finish_questions(state, scored, writing, ctx, budget)
        finally:
            writing.cancel()
            await asyncio.gather(writing, return_exceptions=True)

    async def _finish_questions(self, state, scored, writing, ctx, budget):
        redactor = Redactor(self.d.privacy)
        questions = grade_questions(state)
        behavioral = state.config.kind == 'behavioral'
        if state.fact_checks is None and behavioral:
            # Nobody can look up what happened to the candidate.
            state.fact_checks, state.part_coverage = [], await check_stories(state, questions, self.settings, self.d)
        elif state.fact_checks is None:
            state.fact_checks, state.part_coverage = await asyncio.gather(
                check_facts(state, questions, ctx, self.settings, self.d),
                check_parts(state, questions, self.settings, self.d))
        competencies = {q.competency_id for q in questions}
        request = GradeRequest(questions=questions, competency_ids=sorted(competencies),
                               transcript=state.transcript, language=state.config.language, kind=state.config.kind,
                               role=state.config.role, level=state.config.level,
                               competency_descriptions=state.scenario_topics,
                               fact_checks=state.fact_checks, doubts=open_doubts(state),
                               part_coverage=state.part_coverage or [])
        request = GradeRequest.model_validate(await redactor.structure(request.model_dump()))
        mapping = {q.question_id: q.competency_id for q in questions}
        answers_by_question = {
            question_id: [t for t in request.transcript
                          if answers_question(t) and t.question_id == question_id
                          and t.text.strip() and not is_skip_turn(t)]
            for question_id in mapping
        }
        answered_question_ids = {qid for qid, turns in answers_by_question.items() if turns}
        answered_ids = {mapping[qid] for qid in answered_question_ids}
        not_answered = [CompetencyScore(competency_id=cid, status='insufficient_evidence')
                        for cid in competencies - answered_ids]

        def on_scores(graded: GradingOutcome) -> None:
            if not scored.done():
                scored.set_result(FeedbackRequest(
                    questions=questions, transcript=request.transcript, scores=[*graded.scores, *not_answered],
                    question_evaluations=graded.question_evaluations, language=state.config.language,
                    role=state.config.role, level=state.config.level,
                    competency_descriptions=state.scenario_topics))

        ctx = ctx.model_copy(update={'operation_id': state.grading_operation_id})
        if not self.d.grader:
            outcome = GradingOutcome(status='unavailable')
        else:
            budget.tool_execution()
            try:
                async with span('tool_call', 'grade_interview'):
                    outcome = await external(self.d.grader.grade(ctx, request, on_scores), budget)
                outcome = GradingOutcome.model_validate(await redactor.structure(outcome.model_dump()))
            except CoreError as exc:
                if not exc.retryable:
                    raise
                state.warnings = ['GRADING_PENDING']
                return 202
            if outcome.status == 'unavailable' and outcome.retryable:
                state.warnings = ['GRADING_PENDING']
                return 202
        if outcome.status == 'ready':
            validate_grades(outcome, request, answered_ids, answered_question_ids,
                            dont_know_only_competencies(answers_by_question, mapping))
            scores = {s.competency_id: s for s in outcome.scores}
        else:
            scores = {cid: CompetencyScore(competency_id=cid, status='unavailable') for cid in answered_ids}
        scores.update({s.competency_id: s for s in not_answered})
        public = [PublicScore(competency_id=s.competency_id, status=s.status, score=s.score,
                    evidence=s.evidence, rubric_version=s.rubric_version,
                    rubric_level_matched=s.rubric_level_matched, confidence=s.confidence,
                    signals_found=s.signals_found, signals_missing=s.signals_missing,
                    needs_human_review=s.needs_human_review) for _, s in sorted(scores.items())]
        question_evaluations = {item.question_id: item for item in outcome.question_evaluations}
        for question in questions:
            if question.question_id in question_evaluations:
                continue
            user_turns = [t for t in request.transcript
                          if answers_question(t)
                          and t.question_id == question.question_id and t.text.strip()]
            skipped = bool(user_turns) and all(is_skip_turn(t) for t in user_turns)
            unavailable_answer = (outcome.status != 'ready'
                                  and question.question_id in answered_question_ids)
            reason = ('grading_unavailable' if unavailable_answer
                      else 'skipped' if skipped else 'not_answered')
            if state.config.language == 'vi':
                comment = ('Chưa thể chấm câu trả lời do grader hiện không khả dụng.'
                           if unavailable_answer else
                           'Câu trả lời đã được bỏ qua.' if skipped else
                           'Chưa có câu trả lời để đánh giá.')
            else:
                comment = ('Grading is unavailable for this answer.' if unavailable_answer else
                           'The question was skipped.' if skipped else
                           'No answer was recorded for evaluation.')
            question_evaluations[question.question_id] = QuestionEvaluation(
                question_id=question.question_id, competency_id=question.competency_id,
                question_text=question.text,
                status='unavailable' if unavailable_answer else 'insufficient_evidence',
                reason=reason,
                comment=comment,
            )
        warnings = ['GRADING_UNAVAILABLE'] if outcome.status != 'ready' and answered_ids else []
        if any(item.needs_human_review for item in public):
            warnings.append('NEEDS_HUMAN_REVIEW')
        feedback = outcome.public_feedback if outcome.status == 'ready' else []
        practice_feedback, told = None, []
        if outcome.status == 'ready' and answered_question_ids:
            on_scores(outcome)  # Unless the grader told them already.
            practice_feedback, told = await writing
            if practice_feedback is None and getattr(self.d, 'feedback', None) is not None:
                warnings.append('PRACTICE_FEEDBACK_UNAVAILABLE')
        for item in practice_feedback.question_feedbacks if practice_feedback else []:
            if item.question_id in state.story_parts:  # What the interviewer and the graders went by.
                item.star_parts = state.story_parts[item.question_id].told
                if item.star_sample_answer:
                    item.star_sample_answer = own_story(item.star_sample_answer, item.star_parts, state.config.language)
                    item.sample_answer = '\n'.join(
                        text for _, text in item.star_sample_answer if text)

        conclusion = build_final_conclusion(public, feedback)
        spoken_turn_ids = [
            turn.turn_id for turn in state.transcript
            if turn.role == 'user' and turn.input_mode == 'voice'
        ]
        report = FeedbackReport(summary=final_conclusion(conclusion, state.config.language),
            conclusion=conclusion,
            competencies=public,
            question_evaluations=[question_evaluations[q.question_id] for q in questions],
            feedback=feedback, practice_feedback=practice_feedback, warnings=warnings, council=outcome.council,
            competency_titles=dict(state.scenario_topics),
            spoken_turn_ids=spoken_turn_ids, fact_checks=state.fact_checks)
        state.report = FeedbackReport.model_validate(await redactor.structure(report.model_dump()))
        if state.config.mode == 'practice':
            conclusion = with_hint_penalty(state.report.conclusion, state)
            state.report.conclusion = conclusion
            state.report.summary = final_conclusion(conclusion, state.config.language)

        if outcome.status == 'ready':
            await self._remember(state, budget, warnings, told)
        state.status, state.warnings = 'COMPLETED', warnings
        return 200

    async def _write(self, state, scored: asyncio.Future, ctx, budget):
        """The feedback on every answer and the notes for the memory, once ``scored`` holds what they are about."""
        request = FeedbackRequest.model_validate(
            await Redactor(self.d.privacy).structure((await scored).model_dump()))
        return await asyncio.gather(self._write_feedback(ctx, request, budget), self._told(state, budget))

    async def _write_feedback(self, ctx, request: FeedbackRequest, budget):
        feedback_port = getattr(self.d, 'feedback', None)
        if feedback_port is None:
            return None
        try:
            async with span('step', 'write_feedback'):
                return await external(feedback_port.generate_feedback(ctx, request), budget)
        except Exception:
            return None

    async def _told(self, state, budget) -> list[tuple[str, str]]:
        """New notes on what the candidate told, for the long-term memory."""
        memory_port = getattr(self.d, 'memory', None)
        if memory_port is None:
            return []
        try:
            memory = await external(memory_port.memory_read(state.owner_id), budget)
            known = [note.text for note in memory.told if note.session_id != state.session_id] if memory else []
            return await what_was_told(state, known, self.settings, self.d, budget)
        except Exception as exc:
            record_error('note_what_was_told', exc)
            return []

    async def _finish_problem(self, state, ctx, budget):
        """Live coding and system design are graded as a whole, not question by question."""
        try:
            grade = grade_live if state.live is not None else grade_design
            grading = await grade(state, ctx, self.settings, budget, self.d)
        except CoreError as exc:
            if not exc.retryable:
                raise
            state.warnings = ['GRADING_PENDING']
            return 202
        # The grading already chose the one strength and the one improvement, also between equal sides.
        chosen = {item.kind: item for item in grading.feedback}
        conclusion = build_final_conclusion(grading.competencies, grading.feedback).model_copy(
            update={kind: chosen.get(kind) for kind in ('strength', 'improvement')})
        state.report = FeedbackReport.model_validate(await Redactor(self.d.privacy).structure(FeedbackReport(
            summary=final_conclusion(conclusion, state.config.language), conclusion=conclusion,
            competencies=grading.competencies, feedback=grading.feedback, warnings=grading.warnings,
            competency_titles=dict(state.scenario_topics),
            **{'live_code' if state.live is not None else 'design': grading.report},
            spoken_turn_ids=[turn.turn_id for turn in state.transcript if turn.role == 'user'
                             and (state.live is not None or turn.input_mode == 'voice')],
        ).model_dump()))
        if state.hints and state.report.conclusion:
            state.report.conclusion = with_hint_penalty(state.report.conclusion, state)
            state.report.summary = final_conclusion(state.report.conclusion, state.config.language)
        warnings = list(grading.warnings)
        if grading.status == 'scored':
            await self._remember(state, budget, warnings)
        state.status, state.warnings = 'COMPLETED', warnings
        return 200

    async def _remember(self, state, budget, warnings: list[str], told: list[tuple[str, str]] = ()) -> None:
        """Add the graded interview to the candidate's long-term memory."""
        memory_port = getattr(self.d, 'memory', None)
        if memory_port is None:
            return
        scored_map = {
            item.competency_id: item.score
            for item in state.report.competencies
            if item.status == 'scored' and item.score is not None
        }
        if scored_map:
            now_ts = self.d.clock.now()
            session_rec = MemorySessionRecord(
                session_id=state.session_id,
                date=iso_from_timestamp(now_ts),
                role=state.config.role,
                level=state.config.level,
                scores=scored_map,
                average_score=state.report.conclusion.average_score if state.report.conclusion else None,
                mode=state.config.mode,
                kind=state.config.kind,
                jd_id=state.config.jd_id,
                problems=([task.problem_id for task in state.live.tasks] if state.live else
                          [state.design.problem_id] if state.design else []),
            )
            plan_parts: list[str] = []
            if state.report.practice_feedback is not None:
                ip = state.report.practice_feedback.improvement_plan
                if ip.summary:
                    plan_parts.append(ip.summary)
                if ip.next_session_focus:
                    label = 'Trọng tâm phiên sau' if state.config.language == 'vi' else 'Focus of the next session'
                    plan_parts.append(f'{label}: {ip.next_session_focus}')
                for act in ip.action_items:
                    if act.concrete_actions:
                        topic = state.scenario_topics.get(act.competency_id, act.competency_id).split(':')[0]
                        plan_parts.append(f"{topic}: {'; '.join(act.concrete_actions)}")
            elif state.report.conclusion and state.report.conclusion.improvement:
                plan_parts.append(state.report.conclusion.improvement.text)
            # The plan steers the next technical interview; an empty one leaves it as it is.
            plan_text = '' if state.config.kind != 'technical' else '\n'.join(plan_parts)
            try:
                async with span('tool_call', 'memory_read'):
                    existing_mem = await external(memory_port.memory_read(state.owner_id), budget)
                updated_mem = merge_session_into_memory(
                    existing_mem,
                    candidate_id=state.owner_id,
                    session=session_rec,
                    improvement_plan_text=plan_text,
                    now_ts=now_ts,
                    job_target=_job_target(state, session_rec.date),
                    told=told,
                )
                async with span('tool_call', 'memory_write'):
                    await external(memory_port.memory_write(state.owner_id, updated_mem), budget)
            except Exception:
                warnings.append('MEMORY_WRITE_FAILED')
                state.report = state.report.model_copy(update={'warnings': warnings})
