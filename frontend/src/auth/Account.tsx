import { useEffect, useRef, useState } from "react";

import { signIn, signOut, useSession } from "./session";

/** Signing in, or the menu of the account, in the header. Nothing while there is no sign-in at all. */
export function Account() {
  const { state } = useSession();
  if (state === "off" || state === "starting") return null;
  if (state !== "out") return <Menu named={state === "in"} />;
  return (
    <button
      type="button"
      className="sign-in"
      onClick={() => {
        signIn();
      }}
    >
      Sign in
    </button>
  );
}

/** Somebody without a name has no profile to open yet. */
function Menu({ named }: { named: boolean }) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    const next = (event: Event) => {
      if (event.target instanceof Node && !box.current?.contains(event.target)) setOpen(false);
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      setOpen(false);
      button.current?.focus();
    };
    document.addEventListener("pointerdown", next);
    document.addEventListener("focusin", next);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("pointerdown", next);
      document.removeEventListener("focusin", next);
      document.removeEventListener("keydown", escape);
    };
  }, [open]);

  return (
    <div className="account" ref={box}>
      <button
        ref={button}
        type="button"
        className="account-button"
        aria-label="Your account"
        aria-expanded={open}
        aria-controls="account-menu"
        onClick={() => {
          setOpen(!open);
        }}
      >
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <circle cx="12" cy="8" r="4.25" />
          <path d="M3.5 21c.6-4.6 4-7 8.5-7s7.9 2.4 8.5 7z" />
        </svg>
      </button>
      <div id="account-menu" className="account-menu" hidden={!open}>
        {named && (
          <>
            <a href="#maps">My maps</a>
            <a href="#profile">Your profile</a>
          </>
        )}
        <a href="/privacy" target="_blank" rel="noreferrer">
          Privacy
        </a>
        <button type="button" onClick={signOut}>
          Sign out
        </button>
      </div>
    </div>
  );
}
