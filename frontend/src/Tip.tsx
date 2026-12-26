import { useEffect, useId, useState } from "react";
import { createPortal } from "react-dom";

import { type Term, TERMS } from "./terms";

const WIDTH = 17; // rem, as in the styles
const ROOM = 10; // rem, enough for the longest text
const EDGE = 8; // px to the side of the window

interface Props {
  /** What it is about. A screen reader says "About" and this. */
  about: string;
  text: string;
}

/** A question mark that explains a word: with the mouse, the keyboard or a tap. */
export function Tip({ about, text }: Props) {
  const id = useId();
  const [at, setAt] = useState<DOMRect | null>(null);
  const hide = () => {
    setAt(null);
  };
  const show = (button: HTMLElement) => {
    setAt(button.getBoundingClientRect());
  };

  useEffect(() => {
    if (!at) return;
    const close = (event: Event) => {
      if (!(event instanceof KeyboardEvent) || event.key === "Escape") setAt(null);
    };
    // It would stay where it is while the button scrolls away.
    window.addEventListener("scroll", close, true);
    window.addEventListener("keydown", close);
    return () => {
      window.removeEventListener("scroll", close, true);
      window.removeEventListener("keydown", close);
    };
  }, [at]);

  return (
    <>
      <button
        type="button"
        className="tip-button"
        aria-label={`About: ${about}`}
        aria-describedby={at ? id : undefined}
        onMouseEnter={(event) => {
          show(event.currentTarget);
        }}
        onMouseLeave={hide}
        onFocus={(event) => {
          show(event.currentTarget);
        }}
        onBlur={hide}
        onClick={(event) => {
          show(event.currentTarget);
        }}
      >
        ?
      </button>
      {at &&
        createPortal(
          <span role="tooltip" id={id} className="tip-text" style={place(at)}>
            {text}
          </span>,
          document.body,
        )}
    </>
  );
}

export function TermTip({ term }: { term: Term }) {
  const { name, text } = TERMS[term];
  return <Tip about={name} text={text} />;
}

/** Below the button, or above it near the lower edge, and never outside the window. */
function place({ left, width, top, bottom }: DOMRect) {
  // The text of the page is larger on large screens.
  const rem = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16;
  const middle = left + width / 2 - (WIDTH * rem) / 2;
  const right = window.innerWidth - WIDTH * rem - EDGE;
  return {
    left: Math.max(EDGE, Math.min(middle, right)),
    ...(bottom + ROOM * rem < window.innerHeight
      ? { top: bottom + EDGE }
      : { bottom: window.innerHeight - top + EDGE }),
  };
}
