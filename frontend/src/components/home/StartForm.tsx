'use client';

import { useT } from '@/lib/i18n';
import Link from 'next/link';
import { useEffect, useRef, useState } from 'react';
import { ArrowRight, Check, ChevronDown, Search, Timer } from 'lucide-react';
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
        className={`group flex h-12 w-full cursor-pointer items-center justify-between gap-2 rounded-full border bg-ink-raised px-5 text-left text-sm font-semibold text-ink-foreground outline-none transition-colors ${isOpen ? 'border-accent ring-2 ring-accent' : 'border-ink-line hover:border-accent focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent'}`}
      >
        <span id="role-value" className="truncate">
          {value}
        </span>
        <ChevronDown
          className={`h-4 w-4 shrink-0 text-ink-muted transition-transform ${isOpen ? 'rotate-180' : ''}`}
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

/** Chọn vai trò, cấp độ, thời lượng và ngôn ngữ rồi sang bước tải tài liệu. */
export function StartForm({ initial }: { initial: StartChoice }) {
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
    if (next === 'live_code' && duration < 45) setDuration(45);
  };

  return (
    <section className="ui-ink relative p-6 shadow-lift sm:p-8" aria-labelledby="quick-start">
      <div className="relative">
        <div className="mb-7 flex items-center justify-between gap-3">
          <div>
            <p className="ui-eyebrow">{t('Bắt đầu')}</p>
            <h2 id="quick-start" className="mt-2 text-3xl font-bold tracking-tight">
              {t('Chọn phiên luyện')}
            </h2>
          </div>
          <span className="float-soft flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-primary-light text-primary">
            <Timer className="h-7 w-7" aria-hidden="true" />
          </span>
        </div>
        <div className="mb-5">
          <span className="mb-2 block text-sm font-semibold">{t('Loại phỏng vấn')}</span>
          <SegmentedControl
            label={t('Loại phỏng vấn')}
            tone="ink"
            options={interviewKinds.map((item) => ({ value: item.value, label: t(item.label) }))}
            value={kind}
            onChange={chooseKind}
          />
          <p className="mt-2 text-xs leading-relaxed text-ink-muted">
            {kind === 'behavioral'
              ? t('Kể chuyện thật của bạn: làm việc nhóm, mâu thuẫn, thất bại, tự học…')
              : kind === 'live_code'
                ? t(
                    'Giải một bài toán bằng Python, vừa viết code vừa nói với AI. Bạn cần micro và bàn phím.',
                  )
                : t('Kiến thức và cách làm mà công việc cần.')}
          </p>
          {kind === 'live_code' && !canCall && (
            <p role="alert" className="mt-2 text-xs font-semibold leading-relaxed text-danger">
              {t(
                'Trình duyệt này không dùng được micro cho cuộc gọi. Hãy mở bằng Chrome hoặc Edge bản mới.',
              )}
            </p>
          )}
        </div>
        <div>
          <span id="role-label" className="block text-sm font-semibold">
            {t('Vai trò')}
          </span>
          <RolePicker value={role} onChange={setRole} />
        </div>
        <div className="mt-5">
          <span className="mb-2 block text-sm font-semibold">{t('Cấp độ')}</span>
          <SegmentedControl
            label={t('Cấp độ')}
            tone="ink"
            options={interviewLevels}
            value={level}
            onChange={setLevel}
          />
        </div>
        <div className="mt-5">
          <span className="mb-2 block text-sm font-semibold">{t('Thời lượng')}</span>
          <SegmentedControl
            label={t('Thời lượng')}
            tone="ink"
            options={durations.map((item) => ({ value: item, label: t('{0} phút', item) }))}
            value={duration}
            onChange={setDuration}
          />
        </div>
        <div className="mt-5">
          <span className="mb-2 block text-sm font-semibold">{t('Ngôn ngữ phỏng vấn')}</span>
          <SegmentedControl
            label={t('Ngôn ngữ phỏng vấn')}
            tone="ink"
            options={interviewLanguages}
            value={language}
            onChange={setLanguage}
          />
        </div>
        <div className="mt-5">
          <span className="mb-2 block text-sm font-semibold">{t('Chế độ')}</span>
          <SegmentedControl
            label={t('Chế độ')}
            tone="ink"
            options={interviewModes.map((item) => ({ value: item.value, label: t(item.label) }))}
            value={mode}
            onChange={setMode}
          />
          <p className="mt-2 text-xs leading-relaxed text-ink-muted">
            {kind === 'live_code'
              ? mode === 'practice'
                ? t('Có nút xin gợi ý. Dùng càng nhiều gợi ý thì điểm cách giải càng thấp.')
                : t('Như phỏng vấn thật: AI chỉ gợi ý khi thấy bạn bí.')
              : mode === 'practice'
                ? t(
                    'Được xin gợi ý (mỗi gợi ý trừ 0,5 điểm của câu đó) và làm lại câu trả lời vừa gửi.',
                  )
                : t('Như phỏng vấn thật: không gợi ý, không làm lại.')}
          </p>
        </div>
        <Link
          href={startHref({ role, level, duration, language, mode, kind })}
          className="ui-btn ui-btn-primary group mt-8 flex min-h-14 w-full text-base"
        >
          {t('Tiếp tục')}
          <ArrowRight
            className="h-5 w-5 transition-transform group-hover:translate-x-1"
            aria-hidden="true"
          />
        </Link>
        <p className="mt-3 text-center text-xs leading-relaxed text-ink-muted">
          {t('Tiếp theo: tải CV và mô tả công việc. Bạn xem trước chủ đề rồi mới bắt đầu.')}
        </p>
      </div>
    </section>
  );
}
