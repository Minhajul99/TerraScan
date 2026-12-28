import { useRef } from "react";

import { Account } from "./auth/Account";
import { useSession } from "./auth/session";
import { HowItWorks } from "./HowItWorks";

const STEPS = ["Choose a fire", "Check the dates", "Read the map"];

export type StepNumber = 1 | 2 | 3;

/** The name, where the user is, help and the account. A visitor is at no step. */
export function Header({ step }: { step: StepNumber | null }) {
  const help = useRef<HTMLDialogElement>(null);
  const { state } = useSession();
  return (
    <header className="header">
      <h1>
        <a href="#">TerraScan</a>
      </h1>
      <p className="tagline">Wildfire burn maps from satellites</p>
      {step !== null && (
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
      )}
      {(state === "in" || state === "off") && (
        <a href="#maps" className="to-maps">
          My maps
        </a>
      )}
      <button
        type="button"
        className="help"
        onClick={() => {
          help.current?.showModal();
        }}
      >
        <span className="mark" aria-hidden="true">
          ?
        </span>
        <span className="help-name">How it works</span>
      </button>
      <Account />
      <HowItWorks ref={help} />
    </header>
  );
}
