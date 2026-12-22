import type { Message } from '@/lib/i18n';
import { kindOfTopic } from '@/lib/interview-options';
import type { CoreReport } from '@/types/interview';

/** Tên ngắn của một năng lực: phần trước dấu hai chấm của mô tả đầy đủ. */
export function shortName(title: string): string {
  return (title.split(':')[0] || title).trim().replace(/[.,;]$/, '');
}

const CODES_IN_BRACKETS = /\s*\([A-Z]{3}-[A-Z0-9]{2,}(?:\s*,\s*[A-Z]{3}-[A-Z0-9]{2,})*\)/g;
const CODES = /\b[A-Z]{3}-[A-Z0-9]{2,}\b/g;

/** Lời AI viết cho người chấm, nói lại với chính người dùng: bỏ mã năng lực, xưng "bạn". */
export function toReader(text: string, names: Record<string, string> = {}): string {
  return text
    .replace(CODES_IN_BRACKETS, '')
    .replace(CODES, (code) => (names[code] ? shortName(names[code]) : code))
    .replace(/Ứng viên/g, 'Bạn')
    .replace(/ứng viên/g, 'bạn');
}

/** Báo cáo với tên năng lực ngắn và nhận xét hướng tới người dùng. Trích dẫn giữ nguyên văn. */
export function readableReport(report: CoreReport): CoreReport {
  const names = report.competency_titles ?? {};
  const say = (text: string) => toReader(text, names);
  const item = <T extends { text: string }>(value: T): T => ({ ...value, text: say(value.text) });
  const practice = report.practice_feedback;
  return {
    ...report,
    summary: say(report.summary),
    competency_titles: Object.fromEntries(
      Object.entries(names).map(([id, title]) => [id, shortName(title)]),
    ),
    conclusion: report.conclusion && {
      ...report.conclusion,
      strength: report.conclusion.strength && item(report.conclusion.strength),
      improvement: report.conclusion.improvement && item(report.conclusion.improvement),
    },
    competencies: report.competencies.map((competency) => ({
      ...competency,
      rubric_level_matched: competency.rubric_level_matched && say(competency.rubric_level_matched),
    })),
    feedback: report.feedback.map(item),
    retries: report.retries?.map((retry) => ({
      ...retry,
      evaluation: {
        ...retry.evaluation,
        comment: retry.evaluation.comment && say(retry.evaluation.comment),
      },
    })),
    question_evaluations: report.question_evaluations.map((evaluation) => ({
      ...evaluation,
      comment: evaluation.comment && say(evaluation.comment),
    })),
    practice_feedback: practice && {
      ...practice,
      question_feedbacks: practice.question_feedbacks.map((question) => ({
        ...question,
        strengths: question.strengths.map((s) => ({ ...s, point: say(s.point) })),
        missing_points: question.missing_points.map((m) => ({
          ...m,
          explanation: say(m.explanation),
        })),
      })),
      improvement_plan: {
        ...practice.improvement_plan,
        summary: say(practice.improvement_plan.summary),
        next_session_focus: say(practice.improvement_plan.next_session_focus),
        action_items: practice.improvement_plan.action_items.map((action) => ({
          ...action,
          goal: say(action.goal),
          concrete_actions: action.concrete_actions.map(say),
          practice_focus: say(action.practice_focus),
        })),
      },
    },
  };
}

/** Điểm 1–5 nói thành lời. */
export function scoreWords(score: number): Message {
  if (score >= 4.5) return 'Rất tốt';
  if (score >= 4) return 'Tốt';
  if (score >= 3) return 'Khá, còn vài chỗ cần bù';
  if (score >= 2) return 'Cần luyện thêm';
  return 'Cần ôn lại từ nền tảng';
}

type Dimension = readonly ['accuracy' | 'completeness' | 'explanation', Message];

/** What the three scores of an answer mean. A story has no right or wrong: it is judged as a story. */
export function dimensionsOf(competencyId: string): readonly Dimension[] {
  return kindOfTopic(competencyId) === 'behavioral'
    ? [
        ['accuracy', 'Chuyện cụ thể'],
        ['completeness', 'Đủ các phần'],
        ['explanation', 'Lý do, bài học'],
      ]
    : [
        ['accuracy', 'Chính xác'],
        ['completeness', 'Đủ ý'],
        ['explanation', 'Giải thích'],
      ];
}

/** Vietnamese text of some length always has letters with marks. */
export function isVietnamese(text: string): boolean {
  return /[đ\u0300-\u036f]/i.test(text.normalize('NFD'));
}
