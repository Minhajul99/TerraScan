import { useState } from "react";

import { MapView } from "../map/MapView";
import { SaveForm } from "../SaveForm";
import { Sheet } from "../Sheet";
import { LONGEST_NAME, type Names, nameIsMissing, type Profile, saveAccount } from "./profile";
import { named } from "./session";

/** Once after signing up, when the name is not complete. */
export function FinishAccount({ profile }: { profile: Profile }) {
  const [names, setNames] = useState<Names>({
    firstName: profile.firstName,
    lastName: profile.lastName,
  });
  const field = (key: keyof Names, label: string, autoComplete: string) => (
    <label>
      {label}
      <input
        type="text"
        required
        maxLength={LONGEST_NAME}
        autoComplete={autoComplete}
        value={names[key]}
        onChange={(event) => {
          setNames({ ...names, [key]: event.target.value });
        }}
      />
    </label>
  );
  return (
    <Sheet
      step={null}
      map={<MapView outline={null} focus={null} />}
      panel={
        <section aria-labelledby="finish">
          <h2 id="finish">Finish your account</h2>
          <p>What is your name?</p>
          <SaveForm
            button="Go to the map"
            ready={!nameIsMissing(names)}
            save={async () => {
              await saveAccount({ ...profile, ...names });
              named();
            }}
          >
            {field("firstName", "First name", "given-name")}
            {field("lastName", "Last name", "family-name")}
          </SaveForm>
        </section>
      }
    />
  );
}
