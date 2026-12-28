import { type MouseEvent, useEffect, useEffectEvent } from "react";

import { Problem } from "../api/Problem";
import { isFinished } from "../api/stream";
import type { MapList, MapSummary } from "../api/types";
import { useApi } from "../api/useApi";
import { goHome, goToJob } from "../route";
import { day, dayOf, fireName, measure } from "../words";
import { Shape } from "./Shape";

const AGAIN_MS = 10_000;

/** The maps that the user made before, to open them again. */
export function MyMaps() {
  const { data, latest, error, retry } = useApi<MapList>({ path: "/jobs" });
  const list = data ?? latest;
  const again = useEffectEvent(retry);

  useEffect(() => {
    if (!data?.maps.some(({ status }) => !isFinished(status))) return;
    const timer = setTimeout(() => {
      again();
    }, AGAIN_MS);
    return () => {
      clearTimeout(timer);
    };
  }, [data]);

  return (
    <main className="page">
      <a href="#">Back to the map</a>
      <h1>My maps</h1>
      {error && <Problem error={error} retry={retry} />}
      {!list && !error && <p role="status">Opening your maps…</p>}
      {list?.maps.length === 0 && (
        <>
          <p>You have no maps yet. Choose a fire, and its map will be here.</p>
          <button type="button" className="main" onClick={goHome}>
            Choose a fire
          </button>
        </>
      )}
      {list && list.maps.length > 0 && (
        <>
          <ul className="maps" aria-label="Maps">
            {list.maps.map((map) => (
              <li key={map.id}>
                <Row map={map} />
              </li>
            ))}
          </ul>
          {list.truncated && (
            <p className="aside">
              {list.maps.length === 1
                ? "Only your newest map is shown."
                : `Only your ${String(list.maps.length)} newest maps are shown.`}
            </p>
          )}
          <p className="aside">{list.disclaimer}</p>
        </>
      )}
    </main>
  );
}

function Row({ map }: { map: MapSummary }) {
  const name = map.fire ? fireName(map.fire) : "Area you drew";
  const { look, words } = progressOf(map);
  const open = (event: MouseEvent) => {
    if (event.ctrlKey || event.metaKey || event.shiftKey) return; // a new tab or window
    event.preventDefault();
    goToJob(map.id, name);
  };
  return (
    <a href={`#job=${map.id}`} onClick={open}>
      <Shape outline={map.outline} />
      <strong>{name}</strong>
      <span className="state">
        <span className={`swatch ${look}`} aria-hidden />
        {words}
      </span>
      <span className="when">Fire started {day(map.fire_start)}</span>
      <span className="when">
        {look === "done" ? "Mapped" : "Started"} {dayOf(map.created_at)}
      </span>
      {map.burned_km2 !== null && (
        <span className="size">
          {map.burned_km2 > 0 ? `${measure(map.burned_km2)} km² burned` : "No burned ground found"}
        </span>
      )}
    </a>
  );
}

/** The colours are those of the squares on the map. */
function progressOf(map: MapSummary): { look: "done" | "running" | "waiting" | "failed"; words: string } {
  switch (map.status) {
    case "succeeded":
      return { look: "done", words: "Ready" };
    case "partial":
      return { look: "done", words: "Ready, with gaps" };
    case "failed":
      return { look: "failed", words: "Did not work" };
    case "cancelled":
      return { look: "waiting", words: "You stopped it" };
    case "queued":
      return { look: "waiting", words: "Waiting for a free place" };
    case "running":
      return {
        look: "running",
        words: `${String(map.tiles_done + map.tiles_failed)} of ${String(map.tiles_total)} squares finished`,
      };
    default:
      return { look: "running", words: "Almost ready" };
  }
}
