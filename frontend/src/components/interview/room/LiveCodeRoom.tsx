'use client';

import dynamic from 'next/dynamic';
import { useEffect, useRef, useState } from 'react';
import {
  AlertCircle,
  Check,
  Lightbulb,
  Mic,
  MicOff,
  PhoneOff,
  Play,
  MessageCircleQuestion,
} from 'lucide-react';
import { useT, type Message } from '@/lib/i18n';
import type { Interviewer } from '@/lib/interviewers';
import type { CallPhase, VoiceCall } from '@/lib/voice/call';
import { interjection, linesIn } from '@/lib/voice/interjections';
import type { ChatMessage, CoreSessionView, LiveStep, LiveView } from '@/types/interview';
import { WithCode } from '../ReportParts';
import { Conversation } from './Conversation';
import { RoomView } from './RoomView';
import { useCallState } from './useCallState';

const CodeEditor = dynamic(() => import('./CodeEditor'), { ssr: false });

const STEPS: { step: LiveStep; label: Message }[] = [
  { step: 'clarify', label: 'Hiểu đề' },
  { step: 'approach', label: 'Cách giải' },
  { step: 'code', label: 'Viết code' },
  { step: 'test', label: 'Kiểm thử' },
  { step: 'follow_up', label: 'Hỏi thêm' },
];

/** After a question of the interviewer without an answer, talking is thinking aloud again. */
const ANSWER_MS = 30_000;
/** Without a microphone there is no interview, so the clock stops. */
const LOST_MS = 3000;

export type LiveEvent = 'say' | 'done' | 'hint' | 'idle' | 'silent' | 'time' | 'save';

/**
 * A live-coding interview: talking as in the other calls, and an editor instead of a text box. While
 * the code is written, everything said is kept and only what is meant for the interviewer is answered.
 */
export function LiveCodeRoom({
  view,
  live,
  interviewer,
  messages,
  remainingSeconds,
  paused,
  call,
  joining,
  onJoinCall,
  post,
  onView,
  saveCode,
  onLost,
  onEnd,
}: {
  view: CoreSessionView;
  live: LiveView;
  interviewer: Interviewer;
  messages: ChatMessage[];
  remainingSeconds: number | null;
  paused: boolean;
  call: VoiceCall;
  joining: boolean;
  onJoinCall: () => void;
  post: (path: string, body: unknown) => Promise<CoreSessionView>;
  onView: (view: CoreSessionView) => void;
  /** Set to what brings the code to the backend before a break or an early end. */
  saveCode: { current: (() => Promise<unknown>) | null };
  /** The call broke off and did not come back. */
  onLost: () => void;
  onEnd: () => void;
}) {
  const t = useT();
  const state = useCallState(call);
  const { step } = live;
  const coding = step === 'code';

  // The code survives a reload; the backend gets it with everything that happens.
  const codeKey = `live-code-${view.session_id}-${live.problem_id}`;
  const code = useRef('');
  const loadedKey = useRef('');
  if (loadedKey.current !== codeKey) {
    loadedKey.current = codeKey;
    code.current = sessionStorage.getItem(codeKey) ?? live.code;
  }

  const [asking, setAsking] = useState(false);
  const [expected, setExpected] = useState(false);
  const [waiting, setWaiting] = useState<LiveEvent | null>(null);
  const [running, setRunning] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const aloud = coding && !asking && !expected;
  useEffect(() => call.setThinkingAloud(aloud), [call, aloud]);
  useEffect(() => () => call.setThinkingAloud(false), [call]);

  // One event after another, in the order they happened.
  const queue = useRef<Promise<unknown>>(Promise.resolve());
  const send = (event: LiveEvent, text = '', asked = false): Promise<CoreSessionView> => {
    const body = {
      event,
      text,
      asked,
      problem_id: live.problem_id,
      code: code.current,
      client_turn_id: crypto.randomUUID(),
    };
    const job = queue.current.then(async () => {
      // The second try has the same key, so nothing is recorded twice.
      const next = await post('live', body).catch(async () => {
        await new Promise((resolve) => setTimeout(resolve, 1000));
        return post('live', body);
      });
      onView(next);
      if (next.blocked) setProblem(next.block_message ?? null);
      return next;
    });
    queue.current = job.catch(() => undefined);
    return job;
  };
  const failed = (error: unknown) =>
    setProblem(error instanceof Error ? error.message : t('Không thể xử lý phiên.'));

  const turns = view.transcript ?? [];
  const spokenLast = turns.filter((turn) => turn.role === 'assistant').pop();

  /** An answer: the interviewer replies to it. */
  const answer = async (text: string) => {
    setProblem(null);
    call.think();
    setAsking(false);
    setExpected(false);
    try {
      const next = await send('say', text, coding);
      const reply = (next.transcript ?? []).filter((turn) => turn.role === 'assistant').pop();
      if (next.status === 'ACTIVE' && reply?.turn_id === spokenLast?.turn_id) call.listen('');
    } catch (error) {
      failed(error);
      if (call.snapshot().inCall) call.listen(text);
    }
  };
  const act = async (event: LiveEvent) => {
    setProblem(null);
    setWaiting(event);
    await send(event).catch(failed);
    setWaiting(null);
  };
  const run = async () => {
    if (running) return;
    setProblem(null);
    setRunning(true);
    await post('live/run', { problem_id: live.problem_id, code: code.current })
      .then(onView)
      .catch(failed);
    setRunning(false);
  };
  const toggleAsking = () => {
    if (!asking && call.snapshot().phase === 'speaking') call.listen();
    setAsking(!asking);
  };
  useEffect(() => {
    call.onAnswer = (text) => void answer(text);
    call.onThought = (text) => void send('say', text).catch(() => undefined);
    saveCode.current = () => send('save');
  });
  useEffect(
    () => () => {
      saveCode.current = null;
    },
    [saveCode],
  );

  // The call follows the interview, as in the other room.
  useEffect(() => {
    if (paused) call.suspend();
  }, [call, paused]);
  const wasPaused = useRef(paused);
  useEffect(() => {
    if (wasPaused.current && !paused) onJoinCall();
    wasPaused.current = paused;
  }, [paused, onJoinCall]);
  const lost = !paused && !joining && (!state.inCall || state.phase === 'editing');
  const loseCall = useRef(onLost);
  useEffect(() => {
    loseCall.current = onLost;
  });
  useEffect(() => {
    if (!lost) return;
    const timer = setTimeout(() => loseCall.current(), LOST_MS);
    return () => clearTimeout(timer);
  }, [lost]);

  const said = useRef<string | null>(null);
  const reopened = useRef(turns[turns.length - 1]?.role === 'user');
  useEffect(() => {
    if (!state.inCall || paused || !spokenLast) return;
    if (said.current === spokenLast.turn_id || reopened.current) {
      reopened.current = false;
      said.current = spokenLast.turn_id;
      if (state.phase === 'off') call.listen();
      return;
    }
    said.current = spokenLast.turn_id;
    setAsking(false);
    setExpected(spokenLast.text.includes('?'));
    void call.ask(spokenLast.text, call.snapshot().text);
  }, [call, paused, spokenLast, state.inCall, state.phase]);

  // Silences and the end of the time.
  const typedAt = useRef(0);
  const spokeAt = useRef(0);
  const repliedAt = useRef(0);
  useEffect(() => {
    if (state.text) spokeAt.current = performance.now();
  }, [state.text]);
  const codeEnds = useRef(Infinity);
  useEffect(() => {
    codeEnds.current = performance.now() + (live.code_seconds_left ?? Infinity) * 1000;
  }, [live]);
  const busy = waiting !== null || state.phase === 'speaking' || state.phase === 'thinking';
  const timeUp = remainingSeconds === 0;
  const watch = useRef(() => {});
  useEffect(() => {
    watch.current = () => {
      const now = performance.now();
      if (busy) {
        repliedAt.current = now;
        return;
      }
      if (now - repliedAt.current < 5000) return;
      const tell = (event: LiveEvent) => {
        repliedAt.current = now;
        void act(event);
      };
      if (timeUp && !state.text) return tell('time');
      if (expected && now - Math.max(repliedAt.current, spokeAt.current) > ANSWER_MS)
        setExpected(false);
      if (!coding || state.text) return;
      const due = interjection({
        now,
        typedAt: typedAt.current,
        spokeAt: spokeAt.current,
        repliedAt: repliedAt.current,
        codeEnds: codeEnds.current,
      });
      if (due) tell(due);
    };
  });
  const active = !paused && state.inCall;
  useEffect(() => {
    if (!active) return;
    repliedAt.current = performance.now();
    const timer = setInterval(() => watch.current(), 1000);
    return () => clearInterval(timer);
  }, [active]);

  const shortcuts = (event: React.KeyboardEvent) => {
    if (!(event.ctrlKey || event.metaKey)) return;
    if (event.key === 'Enter') void run();
    else if (event.key === '.' && coding) toggleAsking();
    else return;
    event.preventDefault();
    event.stopPropagation();
  };

  const { phase } = state;
  const status: Record<CallPhase, Message> = {
    off: joining ? 'Đang mở micro…' : 'Đang vào cuộc gọi…',
    speaking: 'Đang nói',
    listening: aloud ? 'Đang nghe, cứ nói khi viết' : 'Đang nghe bạn',
    editing: 'Đang vào cuộc gọi…',
    thinking: 'Đang suy nghĩ',
  };
  const now = STEPS.findIndex((item) => item.step === step);

  return (
    <div
      onKeyDownCapture={shortcuts}
      className="grid gap-4 lg:h-[calc(100dvh-6rem)] lg:min-h-[34rem] lg:grid-cols-[24rem_minmax(0,1fr)]"
    >
      <div className="flex min-h-0 min-w-0 flex-col gap-4">
        <section
          aria-label={t('Cuộc gọi với AI')}
          className="ui-card flex shrink-0 flex-col overflow-hidden"
        >
          <div className="relative flex h-48 items-end justify-between gap-2 p-3">
            <RoomView call={call} paused={paused} interviewer={interviewer} />
            <div className="room-glass relative min-w-0 rounded-2xl px-3.5 py-2">
              <p className="flex flex-wrap items-center gap-2 text-sm font-semibold">
                {t('{0}, người phỏng vấn AI', interviewer.name)}
                {view.mode === 'practice' && (
                  <span className="rounded-md bg-secondary px-1.5 py-0.5 text-[11px] font-medium text-muted">
                    {t('Luyện tập')}
                  </span>
                )}
              </p>
              <p role="status" className="text-sm text-muted">
                {phase === 'listening' && state.muted ? t('Micro đang tắt') : t(status[phase])}
              </p>
            </div>
            <button
              type="button"
              disabled={!state.inCall}
              aria-label={state.muted ? t('Bật micro') : t('Tắt micro')}
              onClick={() => call.setMuted(!state.muted)}
              className={`relative flex h-12 w-12 shrink-0 items-center justify-center rounded-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary disabled:opacity-45 ${
                state.muted
                  ? 'bg-danger-bg text-danger'
                  : 'bg-secondary text-foreground hover:bg-secondary-hover'
              }`}
            >
              {state.muted ? (
                <MicOff className="h-4 w-4" aria-hidden="true" />
              ) : (
                <Mic className="h-4 w-4" aria-hidden="true" />
              )}
            </button>
          </div>
          <div className="flex flex-col gap-3 p-4">
            <p
              aria-live="polite"
              data-testid="interviewer"
              tabIndex={0}
              className="max-h-[9.75rem] overflow-y-auto text-base font-medium leading-relaxed [overflow-wrap:anywhere]"
            >
              {spokenLast?.text}
            </p>
            {(phase === 'listening' || phase === 'thinking') && (
              <div className="space-y-2 border-t border-border-strong pt-3">
                <p
                  data-testid="caption"
                  className={`line-clamp-4 text-sm leading-relaxed [overflow-wrap:anywhere] ${
                    state.text ? 'text-foreground' : 'text-muted'
                  }`}
                >
                  {state.text ||
                    (phase === 'thinking'
                      ? t('AI đang nghĩ câu trả lời.')
                      : aloud
                        ? t('Bạn vừa viết vừa nói mình đang nghĩ gì. AI chỉ đáp khi bạn hỏi.')
                        : t('Cứ từ từ suy nghĩ rồi nói. Lời bạn nói sẽ hiện ở đây.'))}
                </p>
                {phase === 'listening' && !aloud && state.text && (
                  <button
                    type="button"
                    onClick={() => void call.finishAnswer()}
                    className="ui-btn ui-btn-secondary min-h-9 px-4 text-sm"
                  >
                    <Check className="h-4 w-4" aria-hidden="true" />
                    {state.sendsIn === null
                      ? t('Nói xong')
                      : t(
                          'Nói xong (tự gửi sau {0} giây)',
                          Math.max(1, Math.ceil(state.sendsIn / 1000)),
                        )}
                  </button>
                )}
              </div>
            )}
            {(problem || state.notice) && (
              <p role="alert" className="flex items-start gap-2 text-sm text-danger">
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                {problem ?? t(state.notice!)}
              </p>
            )}
          </div>
        </section>

        <section
          aria-labelledby="live-problem"
          tabIndex={0}
          className="ui-card min-h-0 flex-1 space-y-4 overflow-y-auto p-4 text-sm leading-relaxed"
        >
          <div>
            {live.total > 1 && (
              <p className="text-xs font-semibold text-muted">
                {t('Bài {0}/{1}', live.number, live.total)}
              </p>
            )}
            <h2 id="live-problem" className="text-xl font-bold">
              {live.title}
            </h2>
            <p className="mt-2 whitespace-pre-line">
              <WithCode>{live.statement}</WithCode>
            </p>
          </div>
          <div>
            <h3 className="font-semibold">{t('Ví dụ')}</h3>
            <pre className="mt-1 whitespace-pre-wrap rounded-xl bg-secondary p-3 font-mono text-[13px] [overflow-wrap:anywhere]">
              {`${live.example}\n→ ${live.result}`}
            </pre>
          </div>
          {live.facts.length > 0 && (
            <div>
              <h3 className="font-semibold">{t('Đã rõ thêm')}</h3>
              <ul className="mt-1 list-disc space-y-1 pl-5">
                {live.facts.map((fact) => (
                  <li key={fact}>{fact}</li>
                ))}
              </ul>
            </div>
          )}
          {live.hints.length > 0 && (
            <ol aria-label={t('Gợi ý')} className="space-y-1.5">
              {live.hints.map((hint) => (
                <li key={hint} className="flex gap-2 rounded-xl bg-warning-bg px-3 py-2">
                  <Lightbulb className="mt-0.5 h-4 w-4 shrink-0 text-warning" aria-hidden="true" />
                  <span>
                    <WithCode>{hint}</WithCode>
                  </span>
                </li>
              ))}
            </ol>
          )}
          <details>
            <summary className="w-fit cursor-pointer rounded font-medium text-primary underline-offset-4 hover:underline">
              {t('Xem lại những gì đã nói')}
            </summary>
            <div className="mt-3">
              <Conversation messages={messages} traces={{}} />
            </div>
          </details>
        </section>
      </div>

      <section
        aria-label={t('Khung viết code')}
        className="ui-card flex min-h-0 min-w-0 flex-col overflow-hidden"
      >
        <ol className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-border-strong px-4 py-2.5 text-[13px]">
          {STEPS.map((item, index) => (
            <li
              key={item.step}
              aria-current={index === now ? 'step' : undefined}
              className={
                index === now
                  ? 'rounded-full bg-primary px-3 py-0.5 font-semibold text-primary-foreground'
                  : index < now
                    ? ''
                    : 'text-muted'
              }
            >
              {index + 1}. {t(item.label)}
            </li>
          ))}
          <li className="ml-auto text-muted">Python 3.12</li>
        </ol>
        <div className="h-[55vh] min-h-0 lg:h-auto lg:flex-1">
          <CodeEditor
            key={live.problem_id}
            value={code.current}
            label={t('Khung viết code')}
            mentioned={linesIn(spokenLast?.text ?? '')}
            onChange={(next) => {
              code.current = next;
              sessionStorage.setItem(codeKey, next);
              typedAt.current = performance.now();
              call.typed();
            }}
          />
        </div>
        {(running || live.output !== null) && (
          <div className="shrink-0 border-t border-border-strong px-4 py-3">
            <h3 className="text-xs font-semibold text-muted">{t('Kết quả chạy')}</h3>
            <pre
              role="status"
              tabIndex={0}
              className="mt-1 max-h-40 overflow-auto whitespace-pre-wrap font-mono text-[13px] leading-relaxed [overflow-wrap:anywhere]"
            >
              {running
                ? t('Đang chạy…')
                : live.output || t('Chương trình không in ra gì. Thêm print(...) để xem kết quả.')}
            </pre>
          </div>
        )}
        <div className="flex shrink-0 flex-wrap items-center gap-2 border-t border-border-strong px-4 py-3">
          <button
            type="button"
            disabled={running || paused}
            onClick={() => void run()}
            title="Ctrl + Enter"
            className="ui-btn ui-btn-secondary min-h-10 px-4"
          >
            <Play className="h-4 w-4" aria-hidden="true" />
            {running ? t('Đang chạy…') : t('Chạy thử')}
          </button>
          {coding && (
            <>
              <button
                type="button"
                aria-pressed={asking}
                disabled={!state.inCall || phase === 'thinking'}
                onClick={toggleAsking}
                title="Ctrl + ."
                className={`ui-btn min-h-10 px-4 ${asking ? 'ui-btn-primary' : 'ui-btn-secondary'}`}
              >
                <MessageCircleQuestion className="h-4 w-4" aria-hidden="true" />
                {asking ? t('Bạn nói câu hỏi đi') : t('Hỏi AI')}
              </button>
              <button
                type="button"
                disabled={waiting !== null || !state.inCall}
                onClick={() => void act('done')}
                className="ui-btn ui-btn-primary min-h-10 px-4"
              >
                <Check className="h-4 w-4" aria-hidden="true" />
                {t('Viết xong')}
              </button>
            </>
          )}
          {view.mode === 'practice' && now <= 2 && (
            <button
              type="button"
              disabled={waiting !== null || !state.inCall}
              onClick={() => void act('hint')}
              className="ui-btn ui-btn-secondary min-h-10 px-4"
            >
              <Lightbulb className="h-4 w-4" aria-hidden="true" />
              {waiting === 'hint' ? t('Đang nghĩ gợi ý…') : t('Xin gợi ý')}
            </button>
          )}
          <button
            type="button"
            onClick={onEnd}
            className="ui-btn ml-auto min-h-10 bg-danger-bg px-4 text-danger"
          >
            <PhoneOff className="h-4 w-4" aria-hidden="true" />
            {t('Kết thúc sớm')}
          </button>
        </div>
      </section>
    </div>
  );
}
