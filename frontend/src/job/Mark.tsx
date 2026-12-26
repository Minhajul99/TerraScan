/** The mark of a building on the map (map/marks.ts), next to its name. */
export function Mark({ likely }: { likely: boolean }) {
  return (
    <svg className="mark" viewBox="-12 -12 24 24" aria-hidden>
      {likely ? (
        <>
          <path className="casing" d={CORNERS} />
          <path className="likely" d={CORNERS} />
          <circle className="casing" r="2.5" />
          <circle className="core" r="2.25" />
        </>
      ) : (
        <>
          <path className="casing" d={HEXAGON} />
          <path className="possible" d={HEXAGON} />
        </>
      )}
    </svg>
  );
}

const CORNERS =
  "M-3-8 0-9.8 3-8M5.5-6.6 8.5-4.9V-1.5M8.5 1.5V4.9L5.5 6.6M3 8 0 9.8-3 8M-5.5 6.6-8.5 4.9V1.5M-8.5-1.5V-4.9L-5.5-6.6";
const HEXAGON = "M0-6 5.2-3V3L0 6-5.2 3V-3Z";
