import type { DateWindow, Windows } from "../api/types";
import { Facts } from "../Facts";
import { range } from "../words";

interface Props {
  windows: Windows;
  onChange: (windows: Windows) => void;
}

const inWords = ({ start, end }: DateWindow) => (start && end ? range(start, end) : "Not filled in");

/** The days of the images to compare. The suggested ones are mostly right, so the fields are folded. */
export function WindowPicker({ windows, onChange }: Props) {
  return (
    <>
      <Facts
        rows={[
          ["Before the fire", inWords(windows.pre)],
          ["After the fire", inWords(windows.post)],
        ]}
      />
      <details>
        <summary>Change the days</summary>
        <WindowFields
          title="Images before the fire"
          window={windows.pre}
          onChange={(pre) => {
            onChange({ pre, post: windows.post });
          }}
        />
        <WindowFields
          title="Images after the fire"
          window={windows.post}
          onChange={(post) => {
            onChange({ pre: windows.pre, post });
          }}
        />
      </details>
    </>
  );
}

interface FieldsProps {
  title: string;
  window: DateWindow;
  onChange: (window: DateWindow) => void;
}

function WindowFields({ title, window, onChange }: FieldsProps) {
  const today = new Date().toISOString().slice(0, 10);
  return (
    <fieldset>
      <legend>{title}</legend>
      <div className="dates">
        <label>
          First day
          <input
            type="date"
            max={today}
            value={window.start}
            onChange={(event) => {
              onChange({ ...window, start: event.target.value });
            }}
          />
        </label>
        <label>
          Last day
          <input
            type="date"
            max={today}
            value={window.end}
            onChange={(event) => {
              onChange({ ...window, end: event.target.value });
            }}
          />
        </label>
      </div>
    </fieldset>
  );
}
