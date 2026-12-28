import { type ReactNode, useState } from "react";

import { ApiError } from "./api/client";

interface Props {
  button: string;
  /** On the button while it is under way. */
  busy?: string;
  /** Whether what was typed can be saved. */
  ready: boolean;
  save: () => Promise<void>;
  onCancel?: () => void;
  children: ReactNode;
}

/** Fields that are saved together. What was typed stays when saving fails. */
export function SaveForm({ button, busy = "Saving…", ready, save, onCancel, children }: Props) {
  const [state, setState] = useState<"open" | "saving" | ApiError>("open");

  function submit() {
    setState("saving");
    save().then(
      () => {
        setState("open");
      },
      (error: unknown) => {
        if (!(error instanceof ApiError)) throw error;
        setState(error);
      },
    );
  }

  return (
    <form
      className="fields"
      onSubmit={(event) => {
        event.preventDefault();
        submit();
      }}
    >
      {children}
      {state instanceof ApiError && (
        <div role="alert" className="problem">
          <p>{state.message}</p>
        </div>
      )}
      <div className="choices">
        <button type="submit" className="main" disabled={state === "saving" || !ready}>
          {state === "saving" ? busy : button}
        </button>
        {onCancel && (
          <button type="button" onClick={onCancel}>
            Cancel
          </button>
        )}
      </div>
    </form>
  );
}
