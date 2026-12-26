import { useRef } from "react";

import { HowItWorks } from "./HowItWorks";

const STEPS = ["Choose a fire", "Check the dates", "Read the map"];

export type StepNumber = 1 | 2 | 3;

/** The name, where the user is, and help. */
export function Header({ step }: { step: StepNumber }) {
  const help = useRef<HTMLDialogElement>(null);
  return (
    <header className="header">
      <h1>
        <a href="#">TerraScan</a>
      </h1>
      <p className="tagline">Wildfire burn maps from satellites</p>
      <ol className="steps" aria-label="Steps">
        {STEPS.map((title, i) => (
          <li
            key={title}
            className={i + 1 < step ? "past" : undefined}
            aria-current={i + 1 === step ? "step" : undefined}
          >
            <span className="number" aria-hidden>
              {i + 1}
            </span>
            <span className="step-name">{title}</span>
          </li>
        ))}
      </ol>
      <button
        type="button"
        className="help"
        onClick={() => {
          help.current?.showModal();
        }}
      >
        How it works
      </button>
      <HowItWorks ref={help} />
    </header>
  );
}
