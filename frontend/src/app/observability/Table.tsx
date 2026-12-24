import type { ReactNode } from 'react';

/** Names on the left, numbers on the right. On a phone it scrolls sideways inside its card. */
export function Table({
  name,
  head,
  rows,
}: {
  name: string;
  head: string[];
  rows: { key: string; cells: ReactNode[] }[];
}) {
  return (
    <div
      role="region"
      aria-label={name}
      tabIndex={0}
      className="overflow-x-auto focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary"
    >
      <table className="w-full whitespace-nowrap text-right text-sm tabular-nums">
        <thead className="text-xs text-muted">
          <tr>
            {head.map((text) => (
              <th
                key={text}
                scope="col"
                className="px-3 py-2 font-medium first:pl-0 first:text-left last:pr-0"
              >
                {text}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map(({ key, cells: [first, ...others] }) => (
            <tr key={key} className="border-t border-border align-top">
              <th scope="row" className="py-2.5 pr-3 text-left font-medium">
                {first}
              </th>
              {others.map((cell, index) => (
                <td key={head[index + 1]} className="px-3 py-2.5 last:pr-0">
                  {cell}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
