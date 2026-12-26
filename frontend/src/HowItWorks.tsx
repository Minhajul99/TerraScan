import type { Ref } from "react";

import { type Term, TERMS } from "./terms";

const GROUPS: { title: string; terms: Term[] }[] = [
  { title: "On the map", terms: ["severity", "unburned", "low", "moderate", "high", "unknown", "forest"] },
  { title: "Buildings and roads", terms: ["likely", "possibly"] },
  { title: "Recovery", terms: ["recovery", "ndvi", "nbr"] },
];

/** The steps in short, and all the words in one place. */
export function HowItWorks({ ref }: { ref: Ref<HTMLDialogElement> }) {
  return (
    <dialog
      ref={ref}
      className="how-it-works"
      aria-labelledby="how-it-works"
      onClick={(event) => {
        // The content covers the dialog, so this is a click next to it.
        if (event.target === event.currentTarget) event.currentTarget.close();
      }}
    >
      <div>
        <form method="dialog">
          <h2 id="how-it-works">How it works</h2>
          <button type="submit">Close</button>
        </form>
        <p>TerraScan shows how badly a wildfire burned, and how the land recovers.</p>
        <ol>
          <li>
            <strong>Choose a fire.</strong> Pick it from the list or the map, or draw the burned
            area.
          </li>
          <li>
            <strong>Check the dates.</strong> The days before and after the fire are filled in. Then
            choose “Map the burn”. It takes a few minutes.
          </li>
          <li>
            <strong>Read the map.</strong> Click a place to see what was found there. Compare it
            with the photo from before the fire, or look at it in 3D.
          </li>
        </ol>
        {GROUPS.map(({ title, terms }) => (
          <section key={title}>
            <h3>{title}</h3>
            <dl>
              {terms.map((term) => (
                <div key={term}>
                  <dt>{TERMS[term].name}</dt>
                  <dd>{TERMS[term].text}</dd>
                </div>
              ))}
            </dl>
          </section>
        ))}
        <p>
          The maps come from satellite images with 10 m pixels. They do not replace an official
          damage assessment.
        </p>
      </div>
    </dialog>
  );
}
