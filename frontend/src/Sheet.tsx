import type { ReactNode } from "react";

import { Header, type StepNumber } from "./Header";

interface Props {
  step: StepNumber | null;
  panel: ReactNode;
  map: ReactNode;
}

/** The header, and under it the panel next to the map. */
export function Sheet({ step, panel, map }: Props) {
  return (
    <div className="sheet">
      <Header step={step} />
      <main className="frame">{map}</main>
      <div className="side">
        <div className="panel">{panel}</div>
        <footer className="note">
          <p>
            TerraScan supports decisions. It does not replace an official damage assessment.{" "}
            <a href="#credits">Credits and privacy</a>
          </p>
        </footer>
      </div>
    </div>
  );
}
