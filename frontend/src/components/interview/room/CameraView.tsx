import { useEffect, useRef } from 'react';
import { useT } from '@/lib/i18n';

export function CameraView({
  stream,
  className = '',
}: {
  stream: MediaStream;
  className?: string;
}) {
  const t = useT();
  const video = useRef<HTMLVideoElement>(null);
  useEffect(() => {
    if (video.current) video.current.srcObject = stream;
  }, [stream]);
  return (
    <video
      ref={video}
      autoPlay
      playsInline
      muted
      aria-label={t('Hình của bạn, chỉ bạn thấy')}
      className={`-scale-x-100 bg-secondary object-cover ${className}`}
    />
  );
}
