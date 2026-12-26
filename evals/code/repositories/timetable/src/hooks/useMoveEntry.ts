import { useMutation, useQueryClient } from '@tanstack/react-query';
import { moveEntry } from '../api/client';
import type { Entry } from '../generated/types';

export function useMoveEntry(week: string) {
  const queries = useQueryClient();
  return useMutation({
    mutationFn: ({ id, day, hour }: { id: string; day: number; hour: number }) => moveEntry(id, day, hour),
    onMutate: ({ id, day, hour }) => {
      const before = queries.getQueryData<Entry[]>(['week', week]);
      queries.setQueryData<Entry[]>(['week', week], (entries) =>
        entries?.map((entry) => (entry.id === id ? { ...entry, day, hour } : entry)));
      return { before };
    },
    onError: (_error, _move, context) => {
      queries.setQueryData(['week', week], context?.before);
    },
  });
}
