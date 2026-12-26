import { useState } from 'react';
import { useCourseSearch } from '../hooks/useCourseSearch';

export function CourseSearch() {
  const [text, setText] = useState('');
  const { courses, loading } = useCourseSearch(text);
  return (
    <aside>
      <input value={text} onChange={(event) => setText(event.target.value)} placeholder="Course" />
      {loading ? <p>Loading</p> : <ul>{courses.map((course) => <li key={course.id}>{course.title}</li>)}</ul>}
    </aside>
  );
}
