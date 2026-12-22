import { createServer } from 'node:http';
import type { AddressInfo } from 'node:net';
import type { CoachExercise, CoachResponse } from '../src/types/coach';
import type {
  AnswerRetry,
  CandidateMemory,
  CoreReport,
  CoreSessionView,
  MemoryResponse,
} from '../src/types/interview';

/**
 * A stand-in for the Python backend: same routes and types, fixed answers, no AI and no database.
 * The token is the email, so every test that signs in with its own email has its own data.
 */

export const PASSWORD = 'Test-password-1';
/** Signing in with an email that starts like this shows what a candidate without uses left sees. */
export const LIMITED = 'limited';

const CONTENT = {
  vi: {
    questions: [
      'Bạn phân biệt GET, POST, PUT và PATCH khi thiết kế một REST API ra sao?',
      'Vì sao cần chỉ mục trong cơ sở dữ liệu, và khi nào nó làm chậm hệ thống?',
    ],
    topics: ['Thiết kế HTTP API: định tuyến', 'Cơ sở dữ liệu'],
    summary: 'Nắm được phần cơ bản.',
    improvement: 'Ứng viên chưa nói về tính idempotent (BEJ-API).',
    comment: 'Ứng viên nêu đúng vai trò của từng phương thức.',
    blocked: 'Câu trả lời có lời chỉ dẫn cho AI.',
    weakPoint: 'Chưa hiểu tính idempotent của PUT',
    requirements: ['Thiết kế REST API rõ ràng', 'Biết tối ưu truy vấn SQL'],
  },
  en: {
    questions: [
      'How do you choose between GET, POST, PUT and PATCH in a REST API?',
      'Why do databases need indexes, and when do they slow a system down?',
    ],
    topics: ['HTTP API design: routing', 'Databases'],
    summary: 'The basics are there.',
    improvement: 'You did not mention idempotency.',
    comment: 'You described each method correctly.',
    blocked: 'The answer contains instructions for the AI.',
    weakPoint: 'PUT is idempotent, POST is not',
    requirements: ['Designs clear REST APIs', 'Tunes SQL queries'],
  },
};
/** A behavioural interview; the tests hold it in Vietnamese. */
const STORIES = {
  ...CONTENT.vi,
  questions: [
    'Kể về một lần bạn giúp một người trong nhóm đang bị chậm.',
    'Kể về một lần bạn làm hỏng một việc quan trọng.',
  ],
  topics: ['Làm việc nhóm', 'Thất bại và sửa sai'],
  summary: 'Chuyện có thật nhưng thiếu kết quả.',
  improvement: 'Ứng viên chưa kể kết quả (BHV-TEAMWORK).',
  comment: 'Ứng viên kể rõ việc mình làm.',
};
const contentOf = (session: CoreSessionView) =>
  session.kind === 'behavioral' ? STORIES : CONTENT[session.language ?? 'vi'];
const topicIds = (session: CoreSessionView) =>
  session.kind === 'behavioral' ? ['BHV-TEAMWORK', 'BHV-FAILURE'] : ['BEJ-API', 'BEJ-DATA'];

type Account = {
  session: (CoreSessionView & { created_at: string }) | null;
  speechConsent: boolean;
  exercise: CoachExercise;
  /** The real interview date set on the readiness map. */
  interviewDate: string | null;
};

const accounts = new Map<string, Account>();

function account(token: string): Account {
  const existing = accounts.get(token);
  if (existing) return existing;
  const created: Account = {
    session: null,
    speechConsent: false,
    interviewDate: null,
    exercise: {
      exercise_id: 'exercise-1',
      kind: 'explain',
      task: 'Giải thích bằng lời của bạn vì sao PUT gọi lại nhiều lần vẫn cho cùng kết quả.',
      minutes: 5,
      starter_code: '',
      tests: '',
      attempts: [],
      passed: false,
      attempts_left: 5,
      solution: null,
    },
  };
  accounts.set(token, created);
  return created;
}

function newSession(
  language: 'vi' | 'en',
  mode: 'exam' | 'practice',
  kind: 'technical' | 'behavioral',
): Account['session'] {
  return {
    mode,
    kind,
    hints: [],
    hints_left: 0,
    can_redo: false,
    session_id: crypto.randomUUID(),
    created_at: new Date().toISOString(),
    revision: 0,
    status: 'PREPARING',
    language,
    coding_remaining_seconds: null,
    coding_minutes: null,
    remaining_seconds: 1800,
    question_id: null,
    utterance: null,
    progress: { asked: 0, total: CONTENT[language].questions.length },
    warnings: [],
    action: null,
    reason: null,
    scenario_preview: null,
    citations: [],
    transcript: [],
  };
}

function ask(session: CoreSessionView, index: number) {
  session.question_id = `question-${index + 1}`;
  session.utterance = contentOf(session).questions[index];
  session.progress.asked = index + 1;
  if (session.mode === 'practice') {
    session.hints = (givenHints.get(session.session_id) ?? [])
      .filter((hint) => hint.question_id === session.question_id)
      .map((hint) => hint.text);
    session.hints_left = 2 - session.hints.length;
  }
  session.transcript!.push({
    turn_id: `assistant-${index + 1}`,
    role: 'assistant',
    question_id: session.question_id,
    text: contentOf(session).questions[index],
  });
}

/** Grading always answers "pending" once, as it does while the graders are still working. */
function finish(session: CoreSessionView): number {
  const started = session.status === 'FINISHING';
  session.status = started ? 'COMPLETED' : 'FINISHING';
  session.utterance = null;
  session.question_id = null;
  session.coding_minutes = session.kind === 'behavioral' ? null : 20;
  return started ? 200 : 202;
}

/** Answers given again after the interview, per session. */
const retries = new Map<string, AnswerRetry[]>();
/** Practice: the hints given, per session, and the session before its last answer. */
const givenHints = new Map<string, { question_id: string; text: string; created_at: number }[]>();
const beforeAnswer = new Map<string, string>();

/** How spoken answers went, by turn id. */
const timings = new Map<string, { talk_ms: number; wait_ms: number }>();

function control(session: CoreSessionView, action: string, body: Record<string, unknown>): number {
  let status = 200;
  if (action === 'retry') {
    const own = retries.get(session.session_id) ?? [];
    own.push({
      retry_id: `retry-${own.length + 1}`,
      question_id: String(body.question_id),
      answer: String(body.answer),
      input_mode: 'text',
      created_at: Date.now() / 1000,
      evaluation: {
        ...report(session).question_evaluations[0],
        completeness: 4,
        comment: 'Lần này bạn đã nói về tính idempotent.',
      },
    });
    retries.set(session.session_id, own);
    session.revision += 1;
    return status;
  }
  if (action === 'hint') {
    const own = givenHints.get(session.session_id) ?? [];
    own.push({
      question_id: session.question_id!,
      text: `Gợi ý ${session.hints!.length + 1}: nghĩ xem gọi lại nhiều lần thì sao.`,
      created_at: Date.now() / 1000,
    });
    givenHints.set(session.session_id, own);
    session.hints = [...session.hints!, own[own.length - 1].text];
    session.hints_left! -= 1;
  } else if (action === 'redo') {
    const before = JSON.parse(beforeAnswer.get(session.session_id)!) as CoreSessionView;
    Object.assign(session, before, { revision: session.revision, can_redo: false });
  } else if (action === 'prepare') {
    session.status = 'READY';
    session.scenario_preview = {
      scenario_digest: 'digest',
      duration_min: 30,
      language: session.language,
      sections: [
        ...topicIds(session).map((id, index) => ({
          competency_id: id,
          topic: contentOf(session).topics[index],
          question_count: 1,
        })),
      ],
    };
  } else if (action === 'start') {
    session.status = 'ACTIVE';
    ask(session, 0);
  } else if (action === 'pause') session.status = 'PAUSED';
  else if (action === 'resume') session.status = 'ACTIVE';
  else if (action === 'finish') status = finish(session);
  else if (action === 'turns') {
    const answer = String(body.answer);
    session.blocked = answer.includes('điểm tối đa');
    session.block_message = session.blocked ? contentOf(session).blocked : null;
    if (!session.blocked) {
      if (session.mode === 'practice')
        beforeAnswer.set(session.session_id, JSON.stringify(session));
      session.transcript!.push({
        turn_id: String(body.client_turn_id),
        role: 'user',
        question_id: session.question_id!,
        text: answer,
        input_mode: body.input_mode === 'voice' ? 'voice' : 'text',
      });
      if (body.timing) timings.set(String(body.client_turn_id), body.timing as never);
      if (session.progress.asked < session.progress.total) ask(session, session.progress.asked);
      else finish(session);
      session.can_redo = session.mode === 'practice' && session.status === 'ACTIVE';
    }
  }
  session.revision += 1;
  return status;
}

function report(session: CoreSessionView): CoreReport {
  const content = contentOf(session);
  const [graded, unanswered] = topicIds(session);
  const hints = givenHints.get(session.session_id) ?? [];
  // Only the first question is graded here.
  const penalty = 0.5 * hints.filter((hint) => hint.question_id === 'question-1').length;
  const answer = session.transcript!.find((turn) => turn.role === 'user');
  const evidence = answer ? [{ turn_id: answer.turn_id, quote: answer.text }] : [];
  return {
    summary: content.summary,
    conclusion: {
      status: 'scored',
      scored_count: 1,
      total_count: 2,
      insufficient_evidence_count: 1,
      unavailable_count: 0,
      average_score: 3 - penalty,
      strength: null,
      improvement: {
        competency_id: graded,
        text: content.improvement,
        evidence,
        basis: 'answer_evidence',
        kind: 'improvement',
      },
    },
    competency_titles: { [graded]: content.topics[0], [unanswered]: content.topics[1] },
    competencies: [
      {
        competency_id: graded,
        status: 'scored',
        score: 3,
        evidence,
        rubric_version: 'v4',
        rubric_level_matched: 'Bạn giải thích được các phương thức HTTP cơ bản.',
      },
      {
        competency_id: unanswered,
        status: 'insufficient_evidence',
        score: null,
        evidence: [],
        rubric_version: 'v4',
      },
    ],
    question_evaluations: [
      {
        question_id: 'question-1',
        competency_id: graded,
        question_text: content.questions[0],
        status: 'scored',
        accuracy: 4,
        completeness: 2,
        explanation: 3,
        comment: content.comment,
        reason: null,
        evidence,
      },
    ],
    feedback: [],
    warnings: [],
    coding_pending: session.kind !== 'behavioral',
    answers: answer ? [{ ...answer, input_mode: 'text' }] : [],
    retries: retries.get(session.session_id) ?? [],
    max_retries: 3,
    mode: session.mode,
    kind: session.kind,
    hints,
    hint_penalty: penalty,
    // The real backend judges the timing; here every spoken answer is short.
    delivery: session.transcript!.flatMap((turn) => {
      const timing = timings.get(turn.turn_id);
      if (!timing) return [];
      return [
        {
          question_id: turn.question_id,
          words: turn.text.split(' ').length,
          fillers: 0,
          talk_seconds: Math.round(timing.talk_ms / 1000),
          pace: null,
          pauses: 0,
          longest_pause_seconds: 0,
          wait_seconds: Math.round(timing.wait_ms / 1000),
          notes: ['short' as const],
        },
      ];
    }),
  };
}

function coach({ session, exercise }: Account): CoachResponse {
  return {
    status: 'ready',
    plan: {
      role: 'Backend Engineer',
      level: 'junior',
      language: 'vi',
      summary: 'Tuần này tập trung vào HTTP.',
      focuses: [
        {
          focus_id: 'focus-1',
          competency_id: 'BEJ-API',
          title: 'Thiết kế HTTP API',
          weak_point: CONTENT[session?.language ?? 'vi'].weakPoint,
          quote: 'PUT giống POST',
          baseline: 2,
          approach: 'teach_back',
          reason: 'Bạn nói được định nghĩa nhưng chưa giải thích được.',
          reading: [],
          exercises: [exercise],
          rechecks: [],
          status: 'active',
        },
      ],
      queue: [],
      next_interview_in_days: 3,
      updated_at: new Date().toISOString(),
      interviews: 1,
    },
  };
}

function memory({ session, interviewDate }: Account): MemoryResponse {
  const sessions = session
    ? [
        {
          session_id: session.session_id,
          date: session.created_at,
          role: 'Backend Engineer',
          level: 'junior' as const,
          scores: { [topicIds(session)[0]]: 3 },
          average_score: 3,
          kind: session.kind,
        },
      ]
    : [];
  const profile: CandidateMemory = {
    candidate_id: 'candidate',
    target_role: 'Backend Engineer',
    target_level: 'junior',
    weak_competencies: ['BEJ-API'],
    sessions,
    improvement_plan: CONTENT[session?.language ?? 'vi'].improvement,
    retention_days: 180,
    updated_at: new Date().toISOString(),
    expires_at: new Date(Date.now() + 180 * 86_400_000).toISOString(),
  };
  return {
    exists: true,
    memory: profile,
    dashboard: {
      candidate_id: 'candidate',
      target_role: 'Backend Engineer',
      target_level: 'junior',
      total_sessions: sessions.length,
      weak_competencies: ['BEJ-API'],
      first_average: 3,
      latest_average: 3,
      average_delta: 0,
      sessions,
      competency_trends: [],
      readiness: session
        ? [
            {
              jd_id: 'jd',
              role: 'Backend Engineer',
              level: 'junior',
              last_practiced: session.created_at,
              interview_date: interviewDate,
              kinds: [session.kind ?? 'technical'],
              items: [
                {
                  competency_id: topicIds(session)[0],
                  quotes: [CONTENT[session.language ?? 'vi'].requirements[0]],
                  status: 'weak',
                  latest_score: 3,
                },
                {
                  competency_id: null,
                  quotes: [CONTENT[session.language ?? 'vi'].requirements[1]],
                  status: 'not_asked',
                  latest_score: null,
                },
              ],
            },
          ]
        : [],
    },
    available_competencies: [],
    story_topics: [
      {
        competency_id: 'BHV-TEAMWORK',
        titles: { vi: 'Làm việc nhóm', en: 'Teamwork' },
        levels: ['intern', 'junior', 'middle', 'senior'],
      },
      {
        competency_id: 'BHV-LEADERSHIP',
        titles: { vi: 'Dẫn dắt', en: 'Leadership' },
        levels: ['middle', 'senior'],
      },
    ],
  };
}

type Reply = [status: number, body: unknown];
const error = (status: number, code: string, message: string, extra = {}): Reply => [
  status,
  { code, message, ...extra },
];

function signIn(email: string): Reply {
  return [200, { token: email, expires_at: 0, user: { id: email, email, role: 'member' } }];
}

function route(method: string, path: string, token: string, body: Record<string, unknown>): Reply {
  if (path === '/api/v1/capabilities')
    return [200, { intake: true, prepare: true, grading: true, speech: { live: true } }];
  if (path === '/api/v1/auth/login')
    return body.password === PASSWORD
      ? signIn(String(body.email))
      : error(401, 'INVALID_CREDENTIALS', 'Email hoặc mật khẩu không đúng.');
  if (path === '/api/v1/auth/register') return [201, { message: 'Đã gửi mã xác thực.' }];
  if (path === '/api/v1/auth/verify-email')
    return body.otp === '123456'
      ? signIn(String(body.email))
      : error(400, 'INVALID_OTP', 'Mã OTP không đúng.');

  if (!token) return error(401, 'UNAUTHORIZED', 'Vui lòng đăng nhập lại.');
  const own = account(token);
  if (path === '/api/v1/auth/me')
    return [200, { id: token, email: token, role: 'member', speech_consent: own.speechConsent }];
  if (path === '/api/v1/consent') {
    own.speechConsent = body.consent_speech_to_text === true;
    return [200, { consented: true }];
  }
  if (path === '/api/v1/speech/live') {
    if (!own.speechConsent) return error(403, 'SPEECH_CONSENT_REQUIRED', 'Chưa cho phép.');
    // The tests answer in place of Google; the address only tells them what is asked for.
    return [
      200,
      {
        url: `wss://generativelanguage.googleapis.com/live?kind=${body.kind}`,
        setup: { model: 'models/test' },
        minutes: 10,
      },
    ];
  }
  if (path === '/api/v1/intake')
    return token.startsWith(LIMITED)
      ? error(429, 'ACCOUNT_LIMIT_REACHED', 'Bạn đã dùng hết lượt luyện trong 24 giờ qua.', {
          available_at: Date.UTC(2030, 0, 2, 3, 4) / 1000,
        })
      : [200, { cv_id: 'cv', jd_id: 'jd' }];
  if (path === '/api/v1/coach') return [200, coach(own)];
  if (path.startsWith('/api/v1/coach/exercises/')) {
    const answer = String(body.answer);
    const passed = answer.includes('cùng trạng thái');
    const feedback = passed ? 'Giải thích đúng.' : 'Bạn chưa nói điều gì xảy ra khi gọi lại.';
    const attempt = { at: new Date().toISOString(), answer, passed, feedback, missing: [] };
    own.exercise.attempts = [...own.exercise.attempts, attempt];
    own.exercise.passed = passed;
    own.exercise.attempts_left -= 1;
    return [200, coach(own)];
  }
  if (path === '/api/v1/memory') return [200, memory(own)];
  if (path === '/api/v1/memory/progress') return [200, memory(own).dashboard];
  if (path === '/api/v1/memory/job-targets/jd') {
    own.interviewDate = (body.interview_date as string | null) ?? null;
    return [200, memory(own).dashboard];
  }
  if (path === '/api/v1/sessions')
    return [
      200,
      {
        sessions: own.session
          ? [
              {
                ...own.session,
                role: 'Backend Engineer',
                level: 'junior',
                duration_min: 30,
                average_score: own.session.status === 'COMPLETED' ? 3 : null,
                cv_id: 'cv',
                jd_id: 'jd',
              },
            ]
          : [],
      },
    ];
  if (path === '/core/v1/sessions' && method === 'POST') {
    own.session = newSession(
      body.language === 'en' ? 'en' : 'vi',
      body.mode === 'practice' ? 'practice' : 'exam',
      body.kind === 'behavioral' ? 'behavioral' : 'technical',
    );
    return [201, own.session];
  }
  const [, id, action] = path.match(/^\/core\/v1\/sessions\/([\w-]+)(?:\/(\w+))?$/) ?? [];
  const session = own.session;
  if (!id || session?.session_id !== id)
    return error(404, 'SESSION_NOT_FOUND', 'Không tìm thấy phiên.');
  if (!action) return [200, session];
  if (action === 'traces') return [200, { events: [], next_cursor: 0, has_more: false }];
  if (action === 'report')
    return session.status === 'COMPLETED' ? [200, report(session)] : [202, { report: null }];
  if (body.expected_revision !== session.revision)
    return error(409, 'REVISION_CONFLICT', 'Phiên đã thay đổi.');
  return [control(session, action, body), session];
}

/** Playwright runs this once before the tests and the returned function after them. */
export default async function startBackend() {
  const server = createServer(async (request, response) => {
    const chunks: Buffer[] = [];
    for await (const chunk of request) chunks.push(chunk as Buffer);
    const json = request.headers['content-type']?.startsWith('application/json') && chunks.length;
    const [status, body] = route(
      request.method ?? 'GET',
      new URL(request.url ?? '/', 'http://stub').pathname,
      (request.headers.authorization ?? '').replace('Bearer ', ''),
      json ? JSON.parse(Buffer.concat(chunks).toString()) : {},
    );
    response.writeHead(status, { 'Content-Type': 'application/json' });
    response.end(JSON.stringify(body));
  });
  await new Promise<void>((resolve) =>
    server.listen(Number(process.env.E2E_BACKEND_PORT), '127.0.0.1', resolve),
  );
  console.log(`Stub backend on port ${(server.address() as AddressInfo).port}`);
  return () => new Promise((resolve) => server.close(resolve));
}
