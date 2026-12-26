import type { Position } from "geojson";

import { StepHeading } from "../StepHeading";
import { AreaFacts } from "./AreaFacts";
import { isTooLarge, MAX_AREA_KM2 } from "./size";
import { crosses, newSketch, outlineOf, type Sketch, type Tool } from "./sketch";

const TOOLS: { name: Tool; title: string; about: string; icon: string }[] = [
  { name: "box", title: "Box", about: "Two clicks. The quickest way.", icon: "M4 6h16v12H4z" },
  {
    name: "corners",
    title: "Free shape",
    about: "Follow the edge of the fire, corner by corner.",
    icon: "M5 9l8-5 7 7-4 9-10-3z",
  },
];

interface Props {
  title: string;
  sketch: Sketch;
  pointer: Position | null;
  onSketch: (sketch: Sketch) => void;
  onUse: () => void;
  onCancel: () => void;
}

/** Choose how to draw, and see how large the area is. The map says what to do next. */
export function DrawPanel({ title, sketch, pointer, onSketch, onUse, onCancel }: Props) {
  const shape = outlineOf(sketch, pointer);
  const surface = shape?.type === "Polygon" ? shape : null;
  const tooLarge = surface !== null && isTooLarge(surface);
  return (
    <section aria-labelledby="draw">
      <StepHeading id="draw" focus onBack={onCancel}>
        {title}
      </StepHeading>
      <fieldset className="tools-to-draw">
        <legend>Draw with</legend>
        {TOOLS.map(({ name, title: tool, about, icon }) => (
          <label key={name} className="tool">
            <input
              type="radio"
              name="tool"
              checked={sketch.tool === name}
              onChange={() => {
                onSketch(newSketch(name));
              }}
            />
            <svg viewBox="0 0 24 24" aria-hidden>
              <path d={icon} />
            </svg>
            <span>
              <strong>{tool}</strong> {about}
            </span>
          </label>
        ))}
      </fieldset>
      {surface ? (
        <AreaFacts shape={surface} />
      ) : (
        <ol className="how">
          <li>Zoom in until you see the burned area.</li>
          <li>Mark it on the map. The map tells you each step.</li>
          <li>Drag the corners until it fits.</li>
        </ol>
      )}
      {tooLarge && (
        <p role="alert" className="problem">
          This is too large. One map can have at most {MAX_AREA_KM2} km². Make the area smaller.
        </p>
      )}
      <div className="action">
        <button
          type="button"
          className="main"
          disabled={!sketch.closed || tooLarge || crosses(sketch)}
          onClick={onUse}
        >
          Use this area
        </button>
      </div>
    </section>
  );
}
