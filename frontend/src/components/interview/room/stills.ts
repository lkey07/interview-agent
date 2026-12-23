import type { Interviewer } from '@/lib/interviewers';
import anDay from './scene/stills/an-day.webp';
import anDusk from './scene/stills/an-dusk.webp';
import anNight from './scene/stills/an-night.webp';
import anFace from './scene/stills/an-face.webp';
import linhDay from './scene/stills/linh-day.webp';
import linhDusk from './scene/stills/linh-dusk.webp';
import linhNight from './scene/stills/linh-night.webp';
import linhFace from './scene/stills/linh-face.webp';
import minhDay from './scene/stills/minh-day.webp';
import minhDusk from './scene/stills/minh-dusk.webp';
import minhNight from './scene/stills/minh-night.webp';
import minhFace from './scene/stills/minh-face.webp';

/** Pictures of the rooms at three times of day, and the face of who sits there. */
export const STILLS: Record<
  Interviewer['id'],
  Record<'day' | 'dusk' | 'night' | 'face', string>
> = {
  an: { day: anDay.src, dusk: anDusk.src, night: anNight.src, face: anFace.src },
  linh: { day: linhDay.src, dusk: linhDusk.src, night: linhNight.src, face: linhFace.src },
  minh: { day: minhDay.src, dusk: minhDusk.src, night: minhNight.src, face: minhFace.src },
};
