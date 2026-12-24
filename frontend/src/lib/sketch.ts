import type { DesignLink, DesignPart } from '@/types/interview';

export const BOX = { width: 114, height: 62, gapX: 22, gapY: 50 };
const PER_ROW = 3;

export interface PlacedPart extends DesignPart {
  x: number;
  y: number;
}

/**
 * Where the parts of a design go: whoever starts a request on top, and each part below the parts
 * that call it. A row holds three boxes, so that the names stay readable in a narrow panel.
 */
export function layOut(parts: DesignPart[], links: DesignLink[]) {
  const next = new Map(parts.map((part) => [part.name, [] as string[]]));
  const depth = new Map<string, number>();
  for (const link of links) next.get(link.source)?.push(link.target);
  const called = new Set(links.map((link) => link.target));
  // A link back to a part on the way here would never end.
  const visit = (name: string, level: number, way: string[]) => {
    if (way.includes(name) || level <= (depth.get(name) ?? -1)) return;
    depth.set(name, level);
    next.get(name)?.forEach((target) => visit(target, level + 1, [...way, name]));
  };
  parts.filter((part) => !called.has(part.name)).forEach((part) => visit(part.name, 0, []));
  // What is left calls itself in a circle.
  parts.forEach((part) => depth.has(part.name) || visit(part.name, 0, []));

  const rows: DesignPart[][] = [];
  // Each part under the ones that call it, so that few lines cross.
  const side = new Map<string, number>();
  const under = (name: string) => {
    const above = links.flatMap((link) =>
      link.target === name && side.has(link.source) ? [side.get(link.source)!] : [],
    );
    return above.length ? above.reduce((sum, value) => sum + value, 0) / above.length : 0;
  };
  for (const level of [...new Set(depth.values())].sort((a, b) => a - b)) {
    const row = parts
      .filter((part) => depth.get(part.name) === level)
      .sort((a, b) => under(a.name) - under(b.name));
    row.forEach((part, index) => side.set(part.name, index - (row.length - 1) / 2));
    for (let at = 0; at < row.length; at += PER_ROW) rows.push(row.slice(at, at + PER_ROW));
  }
  const widest = Math.max(1, ...rows.map((row) => row.length));
  const width = widest * BOX.width + (widest - 1) * BOX.gapX;
  const placed: PlacedPart[] = rows.flatMap((row, index) => {
    const used = row.length * BOX.width + (row.length - 1) * BOX.gapX;
    return row.map((part, column) => ({
      ...part,
      x: (width - used) / 2 + column * (BOX.width + BOX.gapX),
      y: index * (BOX.height + BOX.gapY),
    }));
  });
  return { placed, width, height: rows.length * (BOX.height + BOX.gapY) - BOX.gapY };
}

interface Point {
  x: number;
  y: number;
}

/** A line from part to part. Rows on the way are passed between their boxes, never through them. */
export function route(from: PlacedPart, to: PlacedPart, placed: PlacedPart[], taken: number[]) {
  const x1 = from.x + BOX.width / 2;
  const x2 = to.x + BOX.width / 2;
  if (from.y === to.y) {
    const right = to.x > from.x;
    const y = from.y + BOX.height / 2;
    if (Math.abs(to.x - from.x) <= BOX.width + BOX.gapX)
      return {
        path: `M${right ? from.x + BOX.width : from.x} ${y} H${right ? to.x : to.x + BOX.width}`,
        points: [],
      };
    // A box in between is passed below.
    const low = from.y + BOX.height;
    const curve = [x1, low, x1, low + 34, x2, low + 34, x2, low];
    return { path: draw(curve), points: along(curve) };
  }
  const way = to.y > from.y ? 1 : -1;
  const step = way * (BOX.height + BOX.gapY);
  // A line up starts and ends beside the lines down.
  const shift = way > 0 ? 0 : 14;
  const end = x2 + shift;
  let at: Point = { x: x1 + shift, y: way > 0 ? from.y + BOX.height : from.y };
  let path = '';
  const points: Point[] = [];
  const bendTo = (x: number, y: number) => {
    const half = (at.y + y) / 2;
    const curve = [at.x, at.y, at.x, half, x, half, x, y];
    path += draw(curve);
    points.push(...along(curve));
    at = { x, y };
  };
  for (let row = from.y + step; row !== to.y; row += step) {
    const boxes = placed.filter((part) => part.y === row).map((part) => part.x);
    const lanes = [Math.min(...boxes) - BOX.gapX / 2, ...boxes.map((x) => x + BOX.width + 11)];
    const wanted = at.x + (end - at.x) / (Math.abs(to.y - row) / Math.abs(step) + 1);
    const lane = lanes.reduce((a, b) => (Math.abs(b - wanted) < Math.abs(a - wanted) ? b : a));
    // Lines that share a gap lie side by side.
    const key = row * 10000 + lane;
    const x = lane + [0, 5, -5][taken.filter((one) => one === key).length % 3];
    taken.push(key);
    bendTo(x, way > 0 ? row : row + BOX.height);
    at.y += way * BOX.height;
    path += `L${at.x} ${at.y}`;
  }
  bendTo(end, way > 0 ? to.y : to.y + BOX.height);
  return { path, points };
}

const draw = ([x, y, ...rest]: number[]) => `M${x} ${y}C${rest.join(' ')}`;

/** Places on a curve, the middle first. The ends are left out: words would hide the arrow. */
function along([ax, ay, bx, by, cx, cy, dx, dy]: number[]): Point[] {
  return [0.5, 0.4, 0.6, 0.3, 0.7].map((t) => {
    const u = 1 - t;
    const mix = (a: number, b: number, c: number, d: number) =>
      u ** 3 * a + 3 * u * u * t * b + 3 * u * t * t * c + t ** 3 * d;
    return { x: mix(ax, bx, cx, dx), y: mix(ay, by, cy, dy) };
  });
}

/** For each line with words, the place on it where they cover the least. */
export function placeWords(lines: { points: Point[]; words: string[] }[], placed: PlacedPart[]) {
  const done: (Point & { half: number; high: number })[] = [];
  const places: (Point | null)[] = lines.map(() => null);
  const place = ({ points, words }: { points: Point[]; words: string[] }, index: number) => {
    if (!words.length || !points.length) return;
    const half = Math.max(...words.map((text) => text.length)) * 2.7 + 3;
    const high = words.length * 6.5;
    const cost = (at: Point) => {
      const covers = (other: Point) =>
        Math.abs(other.x - at.x) < half && Math.abs(other.y - at.y) < high + 1;
      const texts = done.filter(
        (other) =>
          Math.abs(other.x - at.x) < half + other.half &&
          Math.abs(other.y - at.y) < high + other.high,
      );
      const boxes = placed.filter(
        (box) =>
          at.x + half > box.x &&
          at.x - half < box.x + BOX.width &&
          at.y + high > box.y &&
          at.y - high < box.y + BOX.height,
      );
      const crossed = lines.filter((line, one) => one !== index && line.points.some(covers));
      return 10 * (texts.length + boxes.length) + crossed.length;
    };
    const best = points.reduce((a, b) => (cost(b) < cost(a) ? b : a));
    done.push({ ...best, half, high });
    places[index] = best;
  };
  // The short lines first: a long one has more places to choose from.
  lines
    .map((line, index) => ({ line, index }))
    .sort((a, b) => a.line.points.length - b.line.points.length)
    .forEach(({ line, index }) => place(line, index));
  return places;
}

/** The name on at most two lines of a box. */
export function twoLines(name: string, max = 15): string[] {
  if (name.length <= max) return [name];
  const words = name.split(' ');
  let first = words.shift() ?? '';
  while (words.length && `${first} ${words[0]}`.length <= max) first += ` ${words.shift()}`;
  const short = (text: string) => (text.length > max ? `${text.slice(0, max - 1)}…` : text);
  return [short(first), ...(words.length ? [short(words.join(' '))] : [])];
}
