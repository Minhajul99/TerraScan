import type { KeyboardEvent, ReactNode } from "react";

interface Props<Name extends string> {
  label: string;
  tabs: { name: Name; title: string }[];
  open: Name;
  onOpen: (name: Name) => void;
  children: ReactNode;
}

/** Tabs that also work with the arrow keys. The children belong to the open one. */
export function Tabs<Name extends string>({ label, tabs, open, onOpen, children }: Props<Name>) {
  function move(event: KeyboardEvent<HTMLDivElement>) {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
    if (!step) return;
    event.preventDefault();
    const at = tabs.findIndex(({ name }) => name === open);
    const next = tabs.at((at + step) % tabs.length);
    if (!next) return;
    onOpen(next.name);
    document.getElementById(`tab-${next.name}`)?.focus();
  }

  return (
    <>
      <div role="tablist" aria-label={label} className="tabs" onKeyDown={move}>
        {tabs.map(({ name, title }) => (
          <button
            key={name}
            type="button"
            role="tab"
            id={`tab-${name}`}
            aria-selected={name === open}
            aria-controls="tab-panel"
            tabIndex={name === open ? 0 : -1}
            onClick={() => {
              onOpen(name);
            }}
          >
            {title}
          </button>
        ))}
      </div>
      <div role="tabpanel" id="tab-panel" aria-labelledby={`tab-${open}`} className="tab-panel">
        {children}
      </div>
    </>
  );
}
