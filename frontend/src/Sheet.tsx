import type { ReactNode } from "react";

interface Props {
  panel: ReactNode;
  map: ReactNode;
}

/** The panel over the left side of the map. */
export function Sheet({ panel, map }: Props) {
  return (
    <div className="sheet">
      <main className="frame">{map}</main>
      <div className="side">
        <header className="title">
          <h1>
            <a href="#">TerraScan</a>
          </h1>
        </header>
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
