import { useCallback, useEffect, useRef, useState } from 'react';
import type { Message } from '@/lib/i18n';

export interface Camera {
  stream: MediaStream | null;
  problem: Message | null;
  toggle: () => void;
  stop: () => void;
}

/** A mirror for the candidate. The picture never leaves this page. */
export function useCamera(): Camera {
  const [stream, setStream] = useState<MediaStream | null>(null);
  const [problem, setProblem] = useState<Message | null>(null);
  const opening = useRef(0);

  const stop = useCallback(() => {
    opening.current += 1;
    setStream(null);
  }, []);
  useEffect(() => () => stream?.getTracks().forEach((track) => track.stop()), [stream]);

  const toggle = () => {
    if (stream) return stop();
    const attempt = (opening.current += 1);
    setProblem(null);
    navigator.mediaDevices
      .getUserMedia({ video: { width: 640, height: 480, facingMode: 'user' } })
      .then((next) => {
        if (attempt === opening.current) setStream(next);
        else next.getTracks().forEach((track) => track.stop());
      })
      .catch(() => setProblem('Không mở được camera. Bạn vẫn phỏng vấn được mà không cần camera.'));
  };
  return { stream, problem, toggle, stop };
}
