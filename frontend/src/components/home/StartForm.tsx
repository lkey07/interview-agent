'use client';

import { useT, type Message } from '@/lib/i18n';
import Link from 'next/link';
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { ArrowRight, Check, ChevronDown, Search } from 'lucide-react';
import { Portrait, RoomPicture } from '@/components/ui/Room';
import { SegmentedControl } from '@/components/ui/SegmentedControl';
import {
  durations,
  interviewKinds,
  interviewLanguages,
  interviewLevels,
  interviewModes,
  interviewRoles,
  type InterviewKind,
  type InterviewLanguage,
  type InterviewLevel,
  type InterviewModeChoice,
  type InterviewRole,
} from '@/lib/interview-options';
import { interviewerOf } from '@/lib/interviewers';
import { startHref } from '@/lib/sessions';
import { canUseMicrophone } from '@/lib/speech';

type RolePickerProps = {
  value: InterviewRole;
  onChange: (value: InterviewRole) => void;
};

function RolePicker({ value, onChange }: RolePickerProps) {
  const t = useT();
  const [isOpen, setIsOpen] = useState(false);
  const [query, setQuery] = useState('');
  const [activeIndex, setActiveIndex] = useState(0);
  const pickerRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const searchRef = useRef<HTMLInputElement>(null);
  const optionRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const filteredRoles = interviewRoles.filter((role) =>
    role.toLowerCase().includes(query.trim().toLowerCase()),
  );

  useEffect(() => {
    if (!isOpen) return;
    const selectedIndex = filteredRoles.indexOf(value);
    setActiveIndex(selectedIndex >= 0 ? selectedIndex : 0);
    requestAnimationFrame(() => searchRef.current?.focus());
  }, [isOpen]);

  useEffect(() => {
    if (!isOpen) return;
    const handlePointerDown = (event: PointerEvent) => {
      if (!pickerRef.current?.contains(event.target as Node)) setIsOpen(false);
    };
    const handleEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setIsOpen(false);
        triggerRef.current?.focus();
      }
    };
    document.addEventListener('pointerdown', handlePointerDown);
    document.addEventListener('keydown', handleEscape);
    return () => {
      document.removeEventListener('pointerdown', handlePointerDown);
      document.removeEventListener('keydown', handleEscape);
    };
  }, [isOpen]);

  const chooseRole = (role: InterviewRole) => {
    onChange(role);
    setIsOpen(false);
    setQuery('');
    triggerRef.current?.focus();
  };

  const moveActiveOption = (nextIndex: number) => {
    if (!filteredRoles.length) return;
    const boundedIndex = (nextIndex + filteredRoles.length) % filteredRoles.length;
    setActiveIndex(boundedIndex);
    optionRefs.current[boundedIndex]?.focus();
  };

  return (
    <div ref={pickerRef} className="relative mt-2">
      <button
        ref={triggerRef}
        id="role-picker"
        type="button"
        role="combobox"
        aria-haspopup="listbox"
        aria-expanded={isOpen}
        aria-controls="role-options"
        aria-labelledby="role-label role-value"
        onClick={() => setIsOpen((open) => !open)}
        className={`group flex h-12 w-full cursor-pointer items-center justify-between gap-2 rounded-2xl bg-secondary px-4 text-left text-sm font-semibold text-foreground outline-none transition-colors ${isOpen ? 'ring-2 ring-primary' : 'hover:bg-secondary-hover focus-visible:ring-2 focus-visible:ring-primary'}`}
      >
        <span id="role-value" className="truncate">
          {value}
        </span>
        <ChevronDown
          className={`h-4 w-4 shrink-0 text-muted transition-transform ${isOpen ? 'rotate-180' : ''}`}
          aria-hidden="true"
        />
      </button>

      <div
        data-state={isOpen ? 'open' : 'closed'}
        aria-hidden={!isOpen}
        className={`absolute left-0 right-0 top-full z-30 mt-2 origin-top overflow-hidden rounded-2xl border border-border bg-surface p-1 shadow-lg transition-[opacity,transform,visibility,scale,translate] motion-reduce:transition-none ${isOpen ? 'visible translate-y-0 scale-100 opacity-100 duration-150 ease-out' : 'invisible pointer-events-none -translate-y-1 scale-95 opacity-0 duration-100 ease-in'}`}
      >
        <div className="flex items-center gap-2 border-b border-border px-3">
          <Search className="h-4 w-4 shrink-0 text-muted" aria-hidden="true" />
          <input
            ref={searchRef}
            type="search"
            value={query}
            onChange={(event) => {
              setQuery(event.target.value);
              setActiveIndex(0);
            }}
            onKeyDown={(event) => {
              if (event.key === 'ArrowDown') {
                event.preventDefault();
                moveActiveOption(0);
              }
              if (event.key === 'Enter' && filteredRoles.length) {
                event.preventDefault();
                chooseRole(filteredRoles[Math.min(activeIndex, filteredRoles.length - 1)]);
              }
            }}
            aria-label={t('Tìm vai trò')}
            tabIndex={isOpen ? 0 : -1}
            placeholder={t('Tìm vai trò')}
            className="h-10 min-w-0 flex-1 bg-transparent text-sm text-foreground outline-none placeholder:text-muted"
          />
        </div>
        <div
          id="role-options"
          role="listbox"
          aria-labelledby="role-label"
          className="max-h-[332px] overflow-y-auto p-1"
        >
          {filteredRoles.length ? (
            <div className="flex flex-col gap-1">
              {filteredRoles.map((role, index) => {
                const selected = role === value;
                const active = index === activeIndex;
                return (
                  <button
                    key={role}
                    ref={(node) => {
                      optionRefs.current[index] = node;
                    }}
                    type="button"
                    role="option"
                    tabIndex={isOpen ? 0 : -1}
                    aria-selected={selected}
                    onFocus={() => setActiveIndex(index)}
                    onClick={() => chooseRole(role)}
                    onKeyDown={(event) => {
                      if (event.key === 'ArrowDown') {
                        event.preventDefault();
                        moveActiveOption(index + 1);
                      }
                      if (event.key === 'ArrowUp') {
                        event.preventDefault();
                        if (index === 0) searchRef.current?.focus();
                        else moveActiveOption(index - 1);
                      }
                      if (event.key === 'Home') {
                        event.preventDefault();
                        moveActiveOption(0);
                      }
                      if (event.key === 'End') {
                        event.preventDefault();
                        moveActiveOption(filteredRoles.length - 1);
                      }
                      if (event.key === 'Enter') chooseRole(role);
                    }}
                    className={`flex min-h-10 w-full cursor-pointer items-center justify-between gap-2 rounded-xl px-3 py-2 text-left text-sm outline-none ${active ? 'bg-item-hover' : 'bg-transparent'} ${selected ? 'font-medium text-foreground' : 'text-foreground'}`}
                  >
                    <span className="[text-wrap:pretty]">{role}</span>
                    {selected && (
                      <Check className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
                    )}
                  </button>
                );
              })}
            </div>
          ) : (
            <p className="px-3 py-4 text-center text-sm text-muted">
              {t('Không tìm thấy vai trò nào')}
            </p>
          )}
        </div>
      </div>
    </div>
  );
}

export type StartChoice = {
  kind: InterviewKind;
  role: InterviewRole;
  level: InterviewLevel;
  duration: number;
  language: InterviewLanguage;
  mode: InterviewModeChoice;
};

const ABOUT: Record<InterviewKind, Message> = {
  technical: 'Kiến thức và cách làm mà công việc cần.',
  behavioral: 'Kể chuyện thật của bạn: làm việc nhóm, mâu thuẫn, thất bại, tự học…',
  live_code:
    'Giải một bài toán bằng Python, vừa viết code vừa nói với AI. Bạn cần micro và bàn phím.',
  system_design: 'Thiết kế một hệ thống bằng lời, AI vẽ sơ đồ theo những gì bạn nói.',
};

function Choice({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <span className="mb-2 block text-sm font-semibold">{label}</span>
      {children}
    </div>
  );
}

/** The top of the home page: whom to meet, in which room, and what the interview will be like. */
export function StartForm({
  initial,
  title,
  text,
}: {
  initial: StartChoice;
  title: string;
  text: string;
}) {
  const t = useT();
  const [kind, setKind] = useState(initial.kind);
  const [role, setRole] = useState(initial.role);
  const [level, setLevel] = useState(initial.level);
  const [duration, setDuration] = useState(initial.duration);
  const [language, setLanguage] = useState(initial.language);
  const [mode, setMode] = useState(initial.mode);
  const [canCall, setCanCall] = useState(true);
  useEffect(() => setCanCall(canUseMicrophone()), []);
  const chooseKind = (next: InterviewKind) => {
    setKind(next);
    // Half an hour is short for a problem that is also explained, tested and discussed.
    if ((next === 'live_code' || next === 'system_design') && duration < 45) setDuration(45);
  };

  return (
    <section data-kind={kind} aria-label={t('Bắt đầu luyện phỏng vấn')}>
      <div className="bg-field text-white transition-colors duration-500 lg:grid lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
        <div className="relative h-60 overflow-hidden sm:h-80 lg:order-last lg:h-auto">
          {interviewKinds.map(({ value }) => (
            <RoomPicture
              key={value}
              kind={value}
              className={`absolute inset-0 transition-opacity duration-500 ${value === kind ? '' : 'opacity-0'}`}
            />
          ))}
          <p className="absolute bottom-4 left-4 rounded-2xl bg-surface px-4 py-2.5 text-sm text-foreground sm:left-6 lg:bottom-20">
            <span className="font-display text-base font-bold">{interviewerOf(kind).name}</span>
            <span className="text-muted"> · {t('người phỏng vấn AI')}</span>
          </p>
        </div>
        <div className="px-4 pb-16 pt-7 sm:px-6 sm:pt-9 lg:pb-24 lg:pl-[max(1.5rem,calc((100vw-72rem)/2+1.5rem))] lg:pr-10 lg:pt-12">
          <h1 className="text-balance text-4xl font-bold leading-[1.15] sm:text-5xl sm:leading-[1.12]">
            {title}
          </h1>
          <p className="mt-3 max-w-lg text-pretty leading-relaxed sm:text-lg">{text}</p>
          <div role="group" aria-label={t('Loại phỏng vấn')} className="mt-6 grid gap-2.5">
            {interviewKinds.map(({ value, label }) => {
              const chosen = value === kind;
              return (
                <button
                  key={value}
                  type="button"
                  aria-pressed={chosen}
                  aria-labelledby={`kind-${value}`}
                  aria-describedby={`about-${value}`}
                  onClick={() => chooseKind(value)}
                  className={`flex cursor-pointer items-center gap-3.5 rounded-3xl p-2.5 pr-4 text-left transition-colors duration-300 focus-visible:outline focus-visible:outline-[3px] focus-visible:outline-offset-2 focus-visible:outline-sun ${
                    chosen ? 'bg-surface text-foreground' : 'bg-field-deep hover:bg-black/40'
                  }`}
                >
                  <Portrait kind={value} className="h-16 w-16 rounded-2xl" />
                  <span className="min-w-0 flex-1">
                    <span id={`kind-${value}`} className="block font-display text-lg font-bold">
                      {t(label)}
                    </span>
                    <span
                      id={`about-${value}`}
                      className={`block text-pretty text-sm leading-snug ${chosen ? 'text-muted' : ''}`}
                    >
                      {t(ABOUT[value])}
                    </span>
                  </span>
                  <span
                    aria-hidden="true"
                    className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full ${chosen ? 'bg-sun text-sun-foreground' : 'border-2 border-white/50'}`}
                  >
                    {chosen && <Check className="h-4 w-4" strokeWidth={3} />}
                  </span>
                </button>
              );
            })}
          </div>
          {kind === 'live_code' && !canCall && (
            <p role="alert" className="mt-3 rounded-2xl bg-danger-bg px-4 py-3 text-sm text-danger">
              {t(
                'Trình duyệt này không dùng được micro cho cuộc gọi. Hãy mở bằng Chrome hoặc Edge bản mới.',
              )}
            </p>
          )}
        </div>
      </div>

      <div className="relative z-10 mx-auto -mt-9 max-w-6xl px-3 sm:px-6 lg:-mt-14">
        <div className="grid gap-x-6 gap-y-5 rounded-[1.75rem] bg-surface p-5 shadow-lift sm:grid-cols-2 sm:p-7 lg:grid-cols-12">
          <div className="lg:col-span-4">
            <span id="role-label" className="block text-sm font-semibold">
              {t('Vai trò')}
            </span>
            <RolePicker value={role} onChange={setRole} />
          </div>
          <div className="lg:col-span-5">
            <Choice label={t('Cấp độ')}>
              <SegmentedControl
                label={t('Cấp độ')}
                options={interviewLevels}
                value={level}
                onChange={setLevel}
              />
            </Choice>
          </div>
          <div className="lg:col-span-3">
            <Choice label={t('Thời lượng')}>
              <SegmentedControl
                label={t('Thời lượng')}
                options={durations.map((item) => ({ value: item, label: t('{0} phút', item) }))}
                value={duration}
                onChange={setDuration}
              />
            </Choice>
          </div>
          <div className="lg:col-span-4">
            <Choice label={t('Ngôn ngữ phỏng vấn')}>
              <SegmentedControl
                label={t('Ngôn ngữ phỏng vấn')}
                options={interviewLanguages}
                value={language}
                onChange={setLanguage}
              />
            </Choice>
          </div>
          <div className="lg:col-span-4">
            <Choice label={t('Chế độ')}>
              <SegmentedControl
                label={t('Chế độ')}
                options={interviewModes.map((item) => ({
                  value: item.value,
                  label: t(item.label),
                }))}
                value={mode}
                onChange={setMode}
              />
            </Choice>
            <p className="mt-2 text-pretty text-[13px] leading-snug text-muted">
              {kind === 'live_code'
                ? mode === 'practice'
                  ? t('Có nút xin gợi ý. Dùng càng nhiều gợi ý thì điểm cách giải càng thấp.')
                  : t('Như phỏng vấn thật: AI chỉ gợi ý khi thấy bạn bí.')
                : mode === 'practice'
                  ? kind === 'system_design'
                    ? t(
                        'Được xin hai gợi ý (mỗi gợi ý trừ 0,5 điểm) và làm lại câu trả lời vừa gửi.',
                      )
                    : t(
                        'Được xin gợi ý (mỗi gợi ý trừ 0,5 điểm của câu đó) và làm lại câu trả lời vừa gửi.',
                      )
                  : t('Như phỏng vấn thật: không gợi ý, không làm lại.')}
            </p>
          </div>
          <div className="self-start sm:col-span-2 lg:col-span-4 lg:pt-7">
            <Link
              href={startHref({ role, level, duration, language, mode, kind })}
              className="ui-btn ui-btn-primary group flex min-h-[3.25rem] w-full rounded-2xl text-base font-bold"
            >
              {t('Tiếp tục')}
              <ArrowRight
                className="h-5 w-5 transition-transform group-hover:translate-x-1"
                aria-hidden="true"
              />
            </Link>
            <p className="mt-2 text-pretty text-[13px] leading-snug text-muted">
              {t('Tiếp theo: tải CV và mô tả công việc. Bạn xem trước chủ đề rồi mới bắt đầu.')}
            </p>
          </div>
        </div>
      </div>
    </section>
  );
}
