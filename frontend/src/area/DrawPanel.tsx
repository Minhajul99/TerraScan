import { StepHeading } from "../StepHeading";
import { MAX_AREA_KM2 } from "./size";

interface Props {
  title: string;
  /** Size of the sketch so far, null before it is a surface. */
  km2: number | null;
  onCancel: () => void;
}

export function DrawPanel({ title, km2, onCancel }: Props) {
  return (
    <section aria-labelledby="draw">
      <StepHeading id="draw" focus onBack={onCancel}>
        {title}
      </StepHeading>
      <p>
        Mark the corners of the burned area on the map. Mark the first corner again to finish.
      </p>
      <p role="status">
        {km2 === null
          ? `The area can be at most ${String(MAX_AREA_KM2)} km².`
          : `About ${km2.toFixed(km2 < 10 ? 1 : 0)} km² of at most ${String(MAX_AREA_KM2)} km².`}
      </p>
    </section>
  );
}
