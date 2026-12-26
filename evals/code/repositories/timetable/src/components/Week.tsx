import { useQuery } from '@tanstack/react-query';
import { createContext, useState } from 'react';
import { loadWeek } from '../api/client';
import { useMoveEntry } from '../hooks/useMoveEntry';
import { Cell } from './Cell';
import { CourseSearch } from './CourseSearch';

export const WeekContext = createContext({ dragged: '', pointer: { x: 0, y: 0 }, drop: (_day: number, _hour: number) => {} });

export function Week({ week }: { week: string }) {
  const { data: entries = [] } = useQuery({ queryKey: ['week', week], queryFn: () => loadWeek(week) });
  const [dragged, setDragged] = useState('');
  const [pointer, setPointer] = useState({ x: 0, y: 0 });
  const move = useMoveEntry(week);
  const drop = (day: number, hour: number) => {
    move.mutate({ id: dragged, day, hour });
    setDragged('');
  };

  return (
    <WeekContext.Provider value={{ dragged, pointer, drop }}>
      <CourseSearch />
      <div className="week" onPointerMove={(event) => setPointer({ x: event.clientX, y: event.clientY })}>
        {[0, 1, 2, 3, 4].flatMap((day) =>
          Array.from({ length: 12 }, (_, hour) => (
            <Cell key={`${day}-${hour}`} day={day} hour={hour} onDrag={setDragged}
              entry={entries.find((entry) => entry.day === day && entry.hour === hour)} />
          )))}
      </div>
    </WeekContext.Provider>
  );
}
