interface Props {
  id: string;
  /** Move the keyboard here when the step appears, so that nobody starts at the top again. */
  focus: boolean;
  /** The way back to the list of fires. The list itself has none. */
  onBack?: () => void;
  children: string;
}

export function StepHeading({ id, focus, onBack, children }: Props) {
  return (
    <>
      {onBack && (
        <button type="button" className="back" onClick={onBack}>
          <svg viewBox="0 0 24 24" aria-hidden>
            <path d="M15 5l-7 7 7 7" />
          </svg>
          Choose another fire
        </button>
      )}
      <h2 id={id} tabIndex={-1} ref={focus ? moveFocus : undefined}>
        {children}
      </h2>
    </>
  );
}

function moveFocus(heading: HTMLHeadingElement | null) {
  heading?.focus();
}
