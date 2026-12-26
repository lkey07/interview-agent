import type { Course, Entry } from '../generated/types';

const headers = () => ({ Authorization: `Bearer ${sessionStorage.getItem('token')}`, 'Content-Type': 'application/json' });

export async function get<T>(path: string): Promise<T> {
  const response = await fetch(`/api${path}`, { headers: headers() });
  if (response.status === 401) window.location.href = '/login';
  return response.json();
}

export const searchCourses = (text: string) => get<Course[]>(`/courses?q=${encodeURIComponent(text)}`);
export const loadWeek = (week: string) => get<Entry[]>(`/weeks/${week}`);

export async function moveEntry(id: string, day: number, hour: number): Promise<Entry> {
  const response = await fetch(`/api/entries/${id}`, {
    method: 'PATCH', headers: headers(), body: JSON.stringify({ day, hour }),
  });
  if (!response.ok) throw new Error('This hour is taken');
  return response.json();
}
