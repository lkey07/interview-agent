import { useContext } from 'react';
import type { Entry } from '../generated/types';
import { WeekContext } from './Week';

type Props = { day: number; hour: number; entry?: Entry; onDrag: (id: string) => void };

export function Cell({ day, hour, entry, onDrag }: Props) {
  const { dragged, drop } = useContext(WeekContext);
  return (
    <div className="cell" onPointerUp={() => dragged && drop(day, hour)}>
      {entry && <div className="entry" onPointerDown={() => onDrag(entry.id)}>{entry.course.title}</div>}
    </div>
  );
}
