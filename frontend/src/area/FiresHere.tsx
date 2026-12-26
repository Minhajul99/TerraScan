import type { FireList, Outline } from "../api/types";
import { useApi } from "../api/useApi";
import { FIRST_YEAR } from "../fires/FirePicker";
import { boundsOf } from "../map/bounds";
import { day, fireName, hectares } from "../words";
import type { Dates } from "./AreaPanel";

const MOST = 3;

interface Props {
  area: Outline;
  dates: Dates;
  onDates: (dates: Dates) => void;
}

/** Known fires at the place that the user drew, so that nobody has to look up the dates. */
export function FiresHere({ area, dates, onDates }: Props) {
  const query = new URLSearchParams({ bbox: boundsOf(area).join(",") });
  const { data } = useApi<FireList>({ path: `/fires?${query.toString()}` });
  // Without an answer the user can still fill in the dates.
  if (!data) return null;
  const known = data.features
    .map(({ properties }) => properties)
    .filter(({ year, start_date }) => start_date && year >= FIRST_YEAR)
    .sort((a, b) => (b.start_date ?? "").localeCompare(a.start_date ?? ""))
    .slice(0, MOST)
    .map((fire) => {
      const own: Dates = { start: fire.start_date ?? "", end: fire.end_date ?? "" };
      return { fire, own, used: own.start === dates.start && own.end === dates.end };
    });
  if (known.length === 0) return <p>No known fire here since {FIRST_YEAR}. Fill in the dates.</p>;
  return (
    <section aria-labelledby="fires-here">
      <h3 id="fires-here">Known fires here</h3>
      <ul className="fires">
        {known.map(({ fire, own, used }) => (
          <li key={fire.id}>
            <button
              type="button"
              className={used ? "hot" : undefined}
              aria-pressed={used}
              onClick={() => {
                onDates(own);
              }}
            >
              <strong>{fireName(fire)}</strong>
              <span className="when">{fire.start_date && day(fire.start_date)}</span>
              <span className="size">{hectares(fire.area_ha)}</span>
              <span className="extra">{used ? "Its dates are used" : "Use the dates of this fire"}</span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
