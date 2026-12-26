import { canFinish, finish, newSketch, nextStep, type Sketch, undo } from "./sketch";

const isTouch = () => window.matchMedia("(pointer: coarse)").matches;

/** On the map while the user draws: what to do next, and how to correct it. */
export function DrawBar({ sketch, onSketch }: { sketch: Sketch; onSketch: (next: Sketch) => void }) {
  const started = sketch.corners.length > 0;
  return (
    <div className="draw-bar" role="group" aria-label="Drawing">
      <p role="status">{nextStep(sketch, isTouch())}</p>
      {started && (
        <div>
          {canFinish(sketch) && (
            <button
              type="button"
              className="main"
              onClick={() => {
                onSketch(finish(sketch));
              }}
            >
              Finish
            </button>
          )}
          <button
            type="button"
            onClick={() => {
              onSketch(undo(sketch));
            }}
          >
            Undo
          </button>
          <button
            type="button"
            onClick={() => {
              onSketch(newSketch(sketch.tool));
            }}
          >
            Start again
          </button>
        </div>
      )}
    </div>
  );
}
