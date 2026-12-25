import type { AreaCheck, DateWindow } from "../api/types";
import { range } from "../words";

interface Props {
  found: AreaCheck;
  /** Take other days before the fire. */
  onPre: (pre: DateWindow) => void;
}

/** What the API says about the chosen days (spec §5.1). */
export function Advice({ found, onPre }: Props) {
  const earlier = found.pre_previous_year;
  return (
    <>
      {found.season_mismatch && (
        <div className="problem">
          <p>
            The days before and after the fire are in different seasons. Plants change with the
            season, and that can look like burned land.
          </p>
          {earlier && (
            <button
              type="button"
              onClick={() => {
                onPre(earlier);
              }}
            >
              Use {range(earlier.start, earlier.end)} before the fire
            </button>
          )}
        </div>
      )}
      {found.warnings.includes("winter") && (
        <p className="problem">
          Some of these days are in winter. Snow and frozen ground make the result unreliable.
        </p>
      )}
      {found.warnings.includes("post_too_short") && (
        <p className="problem">
          There are fewer than 5 days to look at after the fire. Try again in a few days.
        </p>
      )}
    </>
  );
}
