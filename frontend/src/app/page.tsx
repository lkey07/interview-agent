'use client';

import Link from 'next/link';
import { useEffect, useRef, useState } from 'react';
import {
  ArrowRight,
  BrainCircuit,
  Check,
  ChevronDown,
  Mic2,
  Search,
  ShieldCheck,
  Sparkles,
  Timer,
} from 'lucide-react';
import { SiteHeader } from '@/components/SiteHeader';
import { SegmentedControl } from '@/components/ui/SegmentedControl';
import {
  defaultInterviewLanguage,
  defaultInterviewRole,
  interviewLanguages,
  interviewLevels,
  interviewRoles,
  type InterviewLanguage,
  type InterviewLevel,
  type InterviewRole,
} from '@/lib/interview-options';

const durations = [30, 45, 60];
const steps = [
  {
    number: '01',
    icon: ShieldCheck,
    title: 'Đọc thông báo và đồng ý',
    text: 'Biết mình được phỏng vấn bởi AI, dữ liệu nào được lưu và lưu bao lâu.',
  },
  {
    number: '02',
    icon: BrainCircuit,
    title: 'Chuẩn bị tài liệu',
    text: 'Tải CV và mô tả công việc để cá nhân hóa phiên phỏng vấn.',
  },
  {
    number: '03',
    icon: Check,
    title: 'Duyệt kịch bản',
    text: 'Xem chủ đề và số câu hỏi trước khi bắt đầu.',
  },
  {
    number: '04',
    icon: Mic2,
    title: 'Trả lời theo lượt',
    text: 'Luyện tập cùng AI và theo dõi thời gian còn lại.',
  },
];

type RolePickerProps = {
  value: InterviewRole;
  onChange: (value: InterviewRole) => void;
};

function RolePicker({ value, onChange }: RolePickerProps) {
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
            aria-label="Tìm vai trò"
            tabIndex={isOpen ? 0 : -1}
            placeholder="Tìm vai trò"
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
            <p className="px-3 py-4 text-center text-sm text-muted">Không tìm thấy vai trò nào</p>
          )}
        </div>
      </div>
    </div>
  );
}

const features = [
  {
    icon: BrainCircuit,
    title: 'Theo vị trí ứng tuyển',
    text: 'Chọn vai trò, cấp độ và thời lượng phù hợp.',
    card: 'ui-card',
    tile: 'bg-primary-light text-primary',
    body: 'text-muted',
  },
  {
    icon: Mic2,
    title: 'Hỏi đáp nhiều lượt',
    text: 'Trả lời và nhận câu hỏi tiếp theo trong phiên.',
    card: 'ui-card',
    tile: 'bg-primary-light text-primary',
    body: 'text-muted',
  },
  {
    icon: Timer,
    title: 'Quản lý thời gian',
    text: 'Theo dõi thời gian, tạm dừng và tiếp tục phiên.',
    card: 'ui-card',
    tile: 'bg-primary-light text-primary',
    body: 'text-muted',
  },
];

const highlights = [
  'Câu hỏi theo CV và JD',
  'Duyệt kịch bản trước phiên',
  'Bạn đồng ý thì mới bắt đầu',
];

/** Khung hội thoại trang trí, ghi rõ là ví dụ để không bị hiểu là dữ liệu thật. */
function ConversationPreview() {
  return (
    <figure
      aria-label="Ví dụ minh hoạ một lượt hỏi đáp"
      className="rise-in ui-card relative mt-8 max-w-xl p-4 sm:p-5"
      style={{ animationDelay: '240ms' }}
    >
      <figcaption className="mb-3 flex items-center justify-between text-xs font-semibold text-muted">
        <span className="flex items-center gap-2">
          <span className="relative flex h-2.5 w-2.5">
            <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-pop opacity-60" />
            <span className="relative inline-flex h-2.5 w-2.5 rounded-full bg-pop" />
          </span>
          Phòng phỏng vấn
        </span>
        <span className="ui-chip">Ví dụ minh hoạ</span>
      </figcaption>
      <div className="space-y-3 text-sm">
        <p
          className="rise-in w-fit max-w-[85%] rounded-3xl rounded-tl-md bg-secondary px-4 py-3 text-foreground"
          style={{ animationDelay: '500ms' }}
        >
          Một API đột nhiên chậm hẳn. Bạn kiểm tra gì đầu tiên?
        </p>
        <p
          className="rise-in ml-auto w-fit max-w-[85%] rounded-3xl rounded-tr-md bg-primary-light px-4 py-3 text-foreground"
          style={{ animationDelay: '1100ms' }}
        >
          Em xem độ trễ theo từng chặng để biết nghẽn ở đâu.
        </p>
        <p
          aria-hidden="true"
          className="rise-in flex w-fit items-center gap-1.5 rounded-3xl rounded-tl-md bg-secondary px-4 py-3.5"
          style={{ animationDelay: '1700ms' }}
        >
          {[0, 150, 300].map((delay) => (
            <span
              key={delay}
              className="typing-dot h-1.5 w-1.5 rounded-full bg-primary"
              style={{ animationDelay: `${delay}ms` }}
            />
          ))}
        </p>
      </div>
    </figure>
  );
}

export default function HomePage() {
  const [role, setRole] = useState<InterviewRole>(defaultInterviewRole);
  const [level, setLevel] = useState<InterviewLevel>('junior');
  const [duration, setDuration] = useState(45);
  const [language, setLanguage] = useState<InterviewLanguage>(defaultInterviewLanguage);

  // "Đổi lựa chọn" từ bước tải tài liệu quay về đây kèm lựa chọn đang dùng.
  useEffect(() => {
    const query = new URLSearchParams(window.location.search);
    const selectedRole = interviewRoles.find((item) => item === query.get('role'));
    const selectedLevel = interviewLevels.find((item) => item.value === query.get('level'));
    const selectedDuration = Number(query.get('duration'));
    const selectedLanguage = interviewLanguages.find(
      (item) => item.value === query.get('language'),
    );
    if (selectedRole) setRole(selectedRole);
    if (selectedLevel) setLevel(selectedLevel.value);
    if (durations.includes(selectedDuration)) setDuration(selectedDuration);
    if (selectedLanguage) setLanguage(selectedLanguage.value);
  }, []);

  const startHref = `/candidate/consent?role=${encodeURIComponent(role)}&level=${level}&duration=${duration}&language=${language}`;

  return (
    <div className="app-backdrop min-h-screen text-foreground">
      <SiteHeader active="home" />

      <main className="mx-auto max-w-6xl px-4 pb-16 pt-8 sm:px-6 sm:pt-14 md:pb-24">
        <section
          className="grid items-start gap-10 lg:grid-cols-[1.1fr_.9fr] lg:gap-14"
          aria-label="Giới thiệu và chọn phiên luyện"
        >
          <div className="min-w-0">
            <span className="rise-in ui-chip text-primary">
              <Sparkles className="h-4 w-4" aria-hidden="true" /> Luyện tập cùng AI
            </span>
            <h1
              className="rise-in mt-6 text-balance text-5xl font-extrabold leading-[1.14] tracking-tight text-foreground sm:text-7xl sm:leading-[1.12]"
              style={{ animationDelay: '60ms' }}
            >
              Tự tin <span className="whitespace-nowrap">phỏng vấn</span>{' '}
              <span className="ui-mark whitespace-nowrap">kỹ thuật</span>
            </h1>
            <p
              className="rise-in mt-6 max-w-xl text-pretty text-lg leading-relaxed text-muted sm:text-xl"
              style={{ animationDelay: '120ms' }}
            >
              Chọn vị trí, tải CV và JD để luyện với câu hỏi phù hợp.
            </p>
            <ul
              className="rise-in mt-6 flex flex-wrap gap-x-6 gap-y-2 text-sm font-semibold text-foreground"
              style={{ animationDelay: '180ms' }}
            >
              {highlights.map((item) => (
                <li key={item} className="inline-flex items-center gap-2">
                  <span className="flex h-5 w-5 items-center justify-center rounded-full bg-primary-light text-primary">
                    <Check className="h-3.5 w-3.5" aria-hidden="true" />
                  </span>
                  {item}
                </li>
              ))}
            </ul>
            <ConversationPreview />
          </div>

          <div
            className="rise-in relative z-10 lg:sticky lg:top-28"
            style={{ animationDelay: '140ms' }}
          >
            <section
              className="ui-ink relative p-6 shadow-lift sm:p-8"
              aria-labelledby="quick-start"
            >
              <div className="relative">
                <div className="mb-7 flex items-center justify-between gap-3">
                  <div>
                    <p className="ui-eyebrow">Bắt đầu</p>
                    <h2 id="quick-start" className="mt-2 text-3xl font-bold tracking-tight">
                      Chọn phiên luyện
                    </h2>
                  </div>
                  <span className="float-soft flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-primary-light text-primary">
                    <Timer className="h-7 w-7" aria-hidden="true" />
                  </span>
                </div>
                <div>
                  <span id="role-label" className="block text-sm font-semibold">
                    Vai trò
                  </span>
                  <RolePicker value={role} onChange={setRole} />
                </div>
                <div className="mt-5">
                  <span className="mb-2 block text-sm font-semibold">Cấp độ</span>
                  <SegmentedControl
                    label="Cấp độ"
                    tone="ink"
                    options={interviewLevels}
                    value={level}
                    onChange={setLevel}
                  />
                </div>
                <div className="mt-5">
                  <span className="mb-2 block text-sm font-semibold">Thời lượng</span>
                  <SegmentedControl
                    label="Thời lượng"
                    tone="ink"
                    options={durations.map((item) => ({ value: item, label: `${item} phút` }))}
                    value={duration}
                    onChange={setDuration}
                  />
                </div>
                <div className="mt-5">
                  <span className="mb-2 block text-sm font-semibold">Ngôn ngữ phỏng vấn</span>
                  <SegmentedControl
                    label="Ngôn ngữ phỏng vấn"
                    tone="ink"
                    options={interviewLanguages}
                    value={language}
                    onChange={setLanguage}
                  />
                </div>
                <Link
                  href={startHref}
                  className="ui-btn ui-btn-primary group mt-8 flex min-h-14 w-full text-base"
                >
                  Tiếp tục
                  <ArrowRight
                    className="h-5 w-5 transition-transform group-hover:translate-x-1"
                    aria-hidden="true"
                  />
                </Link>
                <p className="mt-3 text-center text-xs leading-relaxed text-ink-muted">
                  Bạn sẽ duyệt kịch bản trước khi phỏng vấn.
                </p>
              </div>
            </section>
          </div>
        </section>

        {/* Dải trang trí; danh sách vai trò thật nằm trong ô chọn phía trên. */}
        <div aria-hidden="true" className="marquee mt-14 py-2 sm:mt-20">
          <div className="marquee-track">
            {[0, 1].map((copy) => (
              <ul key={copy} className="flex gap-3 pr-3">
                {interviewRoles.map((item) => (
                  <li key={item} className="ui-chip whitespace-nowrap px-5 py-2.5 text-sm">
                    <span className="h-2 w-2 rounded-full bg-primary" />
                    {item}
                  </li>
                ))}
              </ul>
            ))}
          </div>
        </div>

        <section className="mt-14 sm:mt-20" aria-labelledby="how-it-works">
          <div className="max-w-xl">
            <p className="ui-eyebrow">Quy trình</p>
            <h2 id="how-it-works" className="mt-3 text-3xl font-bold tracking-tight sm:text-5xl">
              Cách bắt đầu
            </h2>
          </div>
          <ol className="mt-10 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {steps.map(({ number, icon: Icon, title, text }) => (
              <li key={number}>
                <div className="ui-card group h-full p-6 transition-transform duration-300 hover:-translate-y-1.5">
                  <div className="flex items-center gap-3">
                    <span
                      className="font-display text-2xl font-bold leading-none text-muted"
                      aria-hidden="true"
                    >
                      {number}
                    </span>
                    <span aria-hidden="true" className="h-px flex-1 bg-border-strong" />
                    <span className="ui-icon-tile transition-transform duration-300 group-hover:rotate-12">
                      <Icon className="h-5 w-5" aria-hidden="true" />
                    </span>
                  </div>
                  <h3 className="mt-6 text-balance text-lg font-bold text-foreground">{title}</h3>
                  <p className="mt-2 text-pretty text-sm leading-relaxed text-muted">{text}</p>
                </div>
              </li>
            ))}
          </ol>
        </section>

        <section className="mt-6 grid gap-4 md:grid-cols-3" aria-label="Tính năng">
          {features.map(({ icon: Icon, title, text, card, tile, body }) => (
            <div key={title} className={`p-6 sm:p-7 ${card}`}>
              <span className={`flex h-12 w-12 items-center justify-center rounded-2xl ${tile}`}>
                <Icon className="h-6 w-6" aria-hidden="true" />
              </span>
              <strong className="mt-5 block text-base font-bold text-foreground">{title}</strong>
              <span className={`mt-2 block text-pretty text-sm leading-relaxed ${body}`}>
                {text}
              </span>
            </div>
          ))}
        </section>
      </main>
      <footer className="border-t border-border-strong bg-surface px-4 py-8 text-center text-sm text-muted">
        Interview Agent · Luyện phỏng vấn kỹ thuật cá nhân hóa
      </footer>
    </div>
  );
}
