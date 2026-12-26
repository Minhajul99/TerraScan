import type { ReactNode } from "react";

type Row = [name: string, value: string | null, tip?: ReactNode];

/** Short facts below each other, such as the days that are compared. Leaves out what is unknown. */
export function Facts({ rows }: { rows: Row[] }) {
  return (
    <dl className="facts">
      {rows.map(
        ([name, value, tip]) =>
          value && (
            <div key={name}>
              <dt>
                {name}
                {tip}
              </dt>
              <dd>{value}</dd>
            </div>
          ),
      )}
    </dl>
  );
}
