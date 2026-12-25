import { useState } from "react";

import type { Fire, FireList, FireProperties, Outline, Windows } from "./api/types";
import { type ApiState, useApi } from "./api/useApi";
import { AreaPanel, type Dates } from "./area/AreaPanel";
import { DrawPanel } from "./area/DrawPanel";
import { FirePicker } from "./fires/FirePicker";
import { JobPage } from "./job/JobPage";
import { type Bounds, MapView } from "./map/MapView";
import { Credits } from "./pages/Credits";
import { goHome, goToJob, UNNAMED, useRoute } from "./route";
import { Sheet } from "./Sheet";
import { fireName } from "./words";

/** Where the user is. Drawing can be for a fire whose outline is missing or too large. */
type Step =
  | { name: "pick"; returned: boolean }
  | { name: "draw"; fire: Fire | null; dates: Dates }
  | { name: "area"; fire: Fire | null; dates: Dates; drawn: Outline | null; windows: Windows | null };

const NO_FIRES: Fire[] = [];
const NO_DATES: Dates = { start: "", end: "" };

function datesOf(fire: FireProperties): Dates {
  return { start: fire.start_date ?? "", end: fire.end_date ?? "" };
}

function firesPath(view: Bounds, year: number | null): string {
  const query = new URLSearchParams({ bbox: view.join(",") });
  if (year !== null) query.set("year", String(year));
  return `/fires?${query.toString()}`;
}

export function App() {
  const route = useRoute();
  // Kept here, so that the browser's Back button returns to the same fire and days.
  const [step, setStep] = useState<Step>({ name: "pick", returned: false });
  if (route.page === "credits") return <Credits />;
  if (route.page === "job") {
    return (
      <JobPage
        key={route.id}
        id={route.id}
        title={route.title}
        onBack={() => {
          setStep({ name: "pick", returned: true });
          goHome();
        }}
      />
    );
  }
  return <Choose step={step} setStep={setStep} />;
}

/** Choose the fire, its area and the days to compare. */
function Choose({ step, setStep }: { step: Step; setStep: (step: Step) => void }) {
  const [view, setView] = useState<Bounds | null>(null);
  const [year, setYear] = useState<number | null>(null);
  const [sketch, setSketch] = useState<number | null>(null);

  const fires = useApi<FireList>(
    step.name !== "area" && view ? { path: firesPath(view, year) } : null,
  );
  const drawn = step.name === "area" ? step.drawn : null;
  const picked = step.name === "area" && !drawn ? step.fire : null;
  const precise = useApi<Fire>(picked && { path: `/fires/${String(picked.properties.id)}` });
  const outline = (drawn ?? precise.data?.geometry ?? null) as Outline | null;

  function pick(fire: Fire) {
    const dates = datesOf(fire.properties);
    if (fire.properties.has_outline) setStep({ name: "area", fire, dates, drawn: null, windows: null });
    else draw(fire, dates);
  }

  function draw(fire: Fire | null, dates: Dates) {
    setSketch(null);
    setStep({ name: "draw", fire, dates });
  }

  function back() {
    setStep({ name: "pick", returned: true });
  }

  const title = step.name !== "pick" && step.fire ? fireName(step.fire.properties) : null;
  return (
    <Sheet
      panel={
        <>
          {step.name === "pick" && (
            <FirePicker
              fires={fires}
              year={year}
              returned={step.returned}
              onYear={setYear}
              onPick={pick}
              onDraw={() => {
                draw(null, NO_DATES);
              }}
            />
          )}
          {step.name === "draw" && (
            <DrawPanel title={title ?? "Draw the area"} km2={sketch} onCancel={back} />
          )}
          {step.name === "area" && (
            <AreaPanel
              title={title ?? "Your area"}
              fire={step.fire?.properties ?? null}
              outline={{ ...precise, data: outline ?? undefined } as ApiState<Outline>}
              drawn={step.drawn !== null}
              dates={step.dates}
              onDates={(dates) => {
                setStep({ ...step, dates, windows: null }); // new dates, new suggestion
              }}
              windows={step.windows}
              onWindows={(windows) => {
                setStep({ ...step, windows });
              }}
              onDraw={() => {
                draw(step.fire, step.dates);
              }}
              onBack={back}
              onStarted={(id) => {
                goToJob(id, title ?? UNNAMED);
              }}
            />
          )}
        </>
      }
      map={
        <MapView
          fires={step.name === "area" ? NO_FIRES : (fires.latest?.features ?? NO_FIRES)}
          outline={outline}
          focus={step.name === "pick" ? null : (outline ?? step.fire?.geometry ?? null)}
          drawing={step.name === "draw"}
          onView={setView}
          onPick={(id) => {
            const fire = fires.latest?.features.find((f) => f.properties.id === id);
            if (step.name === "pick" && fire) pick(fire);
          }}
          onSketch={setSketch}
          onDrawn={(shape) => {
            if (step.name === "draw") {
              setStep({ name: "area", fire: step.fire, dates: step.dates, drawn: shape, windows: null });
            }
          }}
        />
      }
    />
  );
}
