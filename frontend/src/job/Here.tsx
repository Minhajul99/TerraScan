import { useEffect, useState } from "react";

import type { LegendEntry, ResultLayer } from "../api/types";
import { classAt } from "../map/classAt";
import type { Place } from "../map/MapView";
import { Meaning } from "./Meaning";
import { Swatch } from "./Swatch";

const LOW = 2; // the class of "possibly affected"
// "best" always has an answer when there is one, and "source" tells which satellite it is from.
const SHOWN = [
  { name: "best", title: "Ground" },
  { name: "source", title: "Seen by" },
];

type Found = { name: string; title: string; entry: LegendEntry | null }[];

/** What the results say about the place that the user clicked. */
export function Here({ place, layers }: { place: Place; layers: ResultLayer[] }) {
  const { lng, lat, asset } = place;
  const key = `${String(lng)} ${String(lat)}`;
  const [answer, setAnswer] = useState<{ key: string; found: Found | null }>();

  useEffect(() => {
    const abort = new AbortController();
    Promise.all(
      SHOWN.flatMap(({ name, title }) => {
        const layer = layers.find((one) => one.name === name);
        return layer
          ? [classAt(layer, lng, lat, abort.signal).then((entry) => ({ name, title, entry }))]
          : [];
      }),
    ).then(
      (found) => {
        setAnswer({ key, found });
      },
      () => {
        if (!abort.signal.aborted) setAnswer({ key, found: null });
      },
    );
    return () => {
      abort.abort();
    };
  }, [key, lng, lat, layers]);

  const current = answer?.key === key ? answer : undefined;
  const known = current?.found?.filter(({ entry }) => entry !== null) ?? [];
  return (
    <div className="here">
      {asset && (
        <p>
          <strong>
            {asset.severity === LOW ? "Possibly affected" : "Likely affected"} {asset.kind}
          </strong>
        </p>
      )}
      {!current && <p role="status">Looking…</p>}
      {current?.found === null && <p>This did not work. Click again to try it once more.</p>}
      {current?.found && known.length === 0 && <p>There is no result here.</p>}
      {known.length > 0 && (
        <dl className="facts">
          {known.map(({ name, title, entry }) => (
            <div key={title}>
              <dt>{title}</dt>
              <dd>
                {name === "best" && <Swatch colour={entry?.colour} />}
                {entry?.label}
                {entry && <Meaning layer={name} value={entry.value} />}
              </dd>
            </div>
          ))}
        </dl>
      )}
      <p className="where">
        {Math.abs(lat).toFixed(4)}° {lat < 0 ? "S" : "N"}, {Math.abs(lng).toFixed(4)}°{" "}
        {lng < 0 ? "W" : "E"}
      </p>
    </div>
  );
}
