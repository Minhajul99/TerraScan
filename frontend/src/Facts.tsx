/** Short facts below each other, such as the days that are compared. Leaves out what is unknown. */
export function Facts({ rows }: { rows: [name: string, value: string | null][] }) {
  return (
    <dl className="facts">
      {rows.map(
        ([name, value]) =>
          value && (
            <div key={name}>
              <dt>{name}</dt>
              <dd>{value}</dd>
            </div>
          ),
      )}
    </dl>
  );
}
