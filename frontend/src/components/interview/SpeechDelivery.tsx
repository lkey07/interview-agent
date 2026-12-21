import { Check, Minus } from 'lucide-react';
import { useT, type Message, type Translate } from '@/lib/i18n';
import type { DeliveryNote, SpokenDelivery, StarSampleAnswer } from '@/types/interview';

const NOTE_LABELS: Record<DeliveryNote, Message> = {
  long_pauses: 'Ngừng lâu giữa chừng',
  slow_start: 'Im lặng lâu trước khi nói',
  fast: 'Nói nhanh',
  slow: 'Nói chậm',
  fillers: 'Nhiều tiếng đệm',
  short: 'Trả lời quá ngắn',
  long: 'Trả lời quá dài',
};

function duration(t: Translate, seconds: number): string {
  const minutes = Math.floor(seconds / 60);
  return minutes ? t('{0} phút {1} giây', minutes, seconds % 60) : t('{0} giây', seconds);
}

function advice(t: Translate, note: DeliveryNote, item: SpokenDelivery): string {
  switch (note) {
    case 'long_pauses':
      return t(
        'Có {0} lần ngừng trên 3 giây, lâu nhất {1} giây. Khi cần nghĩ, hãy nói hướng bạn đang nghĩ thay vì im lặng.',
        item.pauses,
        item.longest_pause_seconds,
      );
    case 'slow_start':
      return t(
        'Bạn im lặng {0} giây rồi mới bắt đầu. Có thể nói “Để em nghĩ một chút”, rồi nêu ý chính trước.',
        item.wait_seconds,
      );
    case 'fast':
      return t(
        'Bạn nói khá nhanh ({0} từ/phút). Chậm lại một chút và ngừng ngắn sau mỗi ý.',
        item.pace,
      );
    case 'slow':
      return t(
        'Bạn nói khá chậm ({0} từ/phút). Chuẩn bị sẵn các ý chính giúp bạn nói liền mạch hơn.',
        item.pace,
      );
    case 'fillers':
      return t(
        'Có ít nhất {0} tiếng đệm như “à, ừm”. Thay chúng bằng một nhịp ngừng ngắn.',
        item.fillers,
      );
    case 'short':
      return t(
        'Câu trả lời khá ngắn ({0}). Thêm lý do hoặc một ví dụ từ việc bạn đã làm.',
        duration(t, item.talk_seconds ?? 0),
      );
    case 'long':
      return t(
        'Câu trả lời dài {0}. Nêu ý chính trong một, hai câu trước rồi mới đi vào chi tiết.',
        duration(t, item.talk_seconds ?? 0),
      );
  }
}

/** How the spoken answers to one question went, and what to change. */
export function QuestionDelivery({ item }: { item: SpokenDelivery }) {
  const t = useT();
  const timed = item.talk_seconds !== undefined;
  if (!timed && item.notes.length === 0) return null;
  return (
    <div>
      <p className="text-xs font-semibold uppercase tracking-wide text-muted">
        {t('Cách bạn nói')}
      </p>
      {timed && (
        <p className="mt-1 flex flex-wrap gap-x-3 gap-y-1 text-[13px] text-muted">
          <span>{t('Nói trong {0}', duration(t, item.talk_seconds!))}</span>
          {item.pace != null && <span>{t('{0} từ/phút', item.pace)}</span>}
        </p>
      )}
      {item.notes.length > 0 ? (
        <ul className="mt-1.5 list-disc space-y-1 pl-5 text-[13px] leading-relaxed">
          {item.notes.map((note) => (
            <li key={note}>{advice(t, note, item)}</li>
          ))}
        </ul>
      ) : (
        <p className="mt-1 text-[13px] text-success">{t('Độ dài và nhịp nói ổn.')}</p>
      )}
    </div>
  );
}

/** How the whole interview was spoken: a few numbers and the habits that came back. */
export function DeliverySummary({ items }: { items: SpokenDelivery[] }) {
  const t = useT();
  const timed = items.filter((item) => item.talk_seconds !== undefined);
  if (timed.length === 0 && items.every((item) => item.notes.length === 0)) return null;
  const paces = items.flatMap((item) => (item.pace == null ? [] : [item.pace]));
  const pauses = timed.reduce((sum, item) => sum + (item.pauses ?? 0), 0);
  const fillers = items.reduce((sum, item) => sum + item.fillers, 0);
  const habits = (Object.keys(NOTE_LABELS) as DeliveryNote[])
    .map((note) => [note, items.filter((item) => item.notes.includes(note)).length] as const)
    .filter(([, count]) => count > 0)
    .sort((a, b) => b[1] - a[1]);
  return (
    <section className="ui-card rise-in space-y-3 p-4 sm:p-5" aria-labelledby="report-delivery">
      <div>
        <h3 id="report-delivery" className="text-base font-semibold">
          {t('Cách bạn nói')}
        </h3>
        <p className="mt-1 text-[13px] text-muted">
          {t('Đo từ âm lượng micro và bản chép lời nói, nên chỉ là ước lượng.')}
        </p>
      </div>
      <p className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
        <span>{t('{0} câu trả lời bằng giọng nói', items.length)}</span>
        {paces.length > 0 && (
          <span>
            {t(
              'trung bình {0} từ/phút',
              Math.round(paces.reduce((a, b) => a + b, 0) / paces.length),
            )}
          </span>
        )}
        {timed.length > 0 && <span>{t('{0} lần ngừng trên 3 giây', pauses)}</span>}
        {fillers > 0 && <span>{t('ít nhất {0} tiếng đệm', fillers)}</span>}
      </p>
      {habits.length > 0 ? (
        <>
          <ul className="space-y-1 text-sm">
            {habits.map(([note, count]) => (
              <li key={note}>
                <span className="font-medium">{t(NOTE_LABELS[note])}</span>
                <span className="text-muted">: {t('{0}/{1} câu', count, items.length)}</span>
              </li>
            ))}
          </ul>
          <p className="text-[13px] text-muted">{t('Mở từng câu hỏi ở trên để xem lời khuyên.')}</p>
        </>
      ) : (
        <p className="text-sm text-success">{t('Độ dài và nhịp nói ổn ở mọi câu.')}</p>
      )}
    </section>
  );
}

const STAR_PARTS: [keyof StarSampleAnswer, Message][] = [
  ['situation', 'Bối cảnh'],
  ['task', 'Nhiệm vụ'],
  ['action', 'Hành động'],
  ['result', 'Kết quả'],
];

/** Which parts of a story the candidate told, for questions about their experience. */
export function StarParts({ parts }: { parts: (keyof StarSampleAnswer)[] }) {
  const t = useT();
  const missing = STAR_PARTS.filter(([part]) => !parts.includes(part));
  return (
    <div>
      <p className="text-xs font-semibold uppercase tracking-wide text-muted">{t('Bố cục STAR')}</p>
      <ul className="mt-1.5 flex flex-wrap gap-2 text-[13px]">
        {STAR_PARTS.map(([part, label]) => {
          const told = parts.includes(part);
          return (
            <li
              key={part}
              className={`inline-flex items-center gap-1 rounded-lg border px-2 py-1 ${
                told
                  ? 'border-success bg-success-bg text-success'
                  : 'border-border-strong text-muted'
              }`}
            >
              {told ? (
                <Check className="h-3.5 w-3.5" aria-hidden="true" />
              ) : (
                <Minus className="h-3.5 w-3.5" aria-hidden="true" />
              )}
              {t(label)}
              <span className="sr-only">{told ? t('đã kể') : t('chưa kể')}</span>
            </li>
          );
        })}
      </ul>
      {missing.length > 0 && (
        <p className="mt-1.5 text-[13px] leading-relaxed text-muted">
          {t(
            'Câu chuyện còn thiếu phần {0}. Xem câu trả lời mẫu theo khung STAR bên dưới.',
            missing.map(([, label]) => t(label).toLowerCase()).join(', '),
          )}
        </p>
      )}
    </div>
  );
}
