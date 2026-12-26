import { useEffect, useState } from 'react';
import { searchCourses } from '../api/client';
import type { Course } from '../generated/types';

export function useCourseSearch(text: string) {
  const [courses, setCourses] = useState<Course[]>([]);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (text.length < 2) return;
    setLoading(true);
    searchCourses(text).then((found) => {
      setCourses(found);
      setLoading(false);
    });
  }, [text]);

  return { courses, loading };
}
