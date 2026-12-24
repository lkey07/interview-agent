import type { DesignLink, DesignPart } from '@/types/interview';

export const BOX = { width: 132, height: 52, gapX: 22, gapY: 50 };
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
  for (const level of [...new Set(depth.values())].sort((a, b) => a - b)) {
    const row = parts.filter((part) => depth.get(part.name) === level);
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

/** The name on at most two lines of a box. */
export function twoLines(name: string, max = 16): string[] {
  if (name.length <= max) return [name];
  const words = name.split(' ');
  let first = words.shift() ?? '';
  while (words.length && `${first} ${words[0]}`.length <= max) first += ` ${words.shift()}`;
  const short = (text: string) => (text.length > max ? `${text.slice(0, max - 1)}…` : text);
  return [short(first), ...(words.length ? [short(words.join(' '))] : [])];
}
