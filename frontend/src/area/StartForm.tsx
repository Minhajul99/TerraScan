import { useState } from "react";

import { Problem } from "../api/Problem";
import type { Job, Sensor } from "../api/types";
import { useSend } from "../api/useSend";

const SENSORS: { name: Sensor; title: string; about: string }[] = [
  { name: "s2", title: "Optical", about: "Shows how badly it burned. Needs a clear sky." },
  { name: "s1", title: "Radar", about: "Shows what burned, also through cloud and smoke." },
];

interface Props {
  /** The rest of the job, null while something about it is missing or wrong. */
  job: object | null;
  onStarted: (id: string) => void;
}

/** Choose the satellites and start the analysis. */
export function StartForm({ job, onStarted }: Props) {
  const [sensors, setSensors] = useState<Sensor[]>(["s2", "s1"]);
  const { send, sending, error } = useSend<Job>(({ id }) => {
    onStarted(id);
  });
  const start = () => {
    send({ path: "/jobs", body: { ...job, sensors } });
  };
  return (
    <>
      <fieldset className="group">
        <legend>Satellites</legend>
        {SENSORS.map(({ name, title, about }) => (
          <label key={name} className="choice">
            <input
              type="checkbox"
              checked={sensors.includes(name)}
              onChange={(event) => {
                setSensors(
                  event.target.checked
                    ? [...sensors, name]
                    : sensors.filter((other) => other !== name),
                );
              }}
            />
            <span>
              <strong>{title}</strong> {about}
            </span>
          </label>
        ))}
      </fieldset>
      {sensors.length === 0 && <p role="status">Choose at least one satellite.</p>}
      {error && <Problem error={error} retry={start} />}
      <div className="action">
        <button
          type="button"
          className="main"
          disabled={!job || sensors.length === 0 || sending}
          onClick={start}
        >
          {sending ? "Starting…" : "Map the burn"}
        </button>
      </div>
    </>
  );
}
