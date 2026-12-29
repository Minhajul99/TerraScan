import { type ReactNode, useEffect, useRef, useState } from "react";

import { ApiError } from "../api/client";
import {
  deleteAccount,
  type Details,
  type Extras,
  loadExtras,
  saveDetails,
  savePicture,
} from "../api/details";
import { Problem } from "../api/Problem";
import {
  clearAccount,
  loadProfile,
  LONGEST_NAME,
  nameIsMissing,
  type Names,
  NEW_ACCOUNT_WAITS_MS,
  type Profile as Person,
  saveNames,
} from "../auth/profile";
import { signIn, signOut, signOutForGood } from "../auth/session";
import { smallPicture } from "../picture";
import { SaveForm } from "../SaveForm";
import { day } from "../words";

type Everything = Person & Extras;

async function load(): Promise<Everything> {
  const [person, extras] = await Promise.all([loadProfile(NEW_ACCOUNT_WAITS_MS), loadExtras()]);
  return { ...person, ...extras };
}

export function Profile() {
  const [attempt, setAttempt] = useState(0);
  const [found, setFound] = useState<Everything | ApiError | null>(null);

  useEffect(() => {
    let here = true;
    load().then(
      (profile) => {
        if (here) setFound(profile);
      },
      (error: unknown) => {
        if (!(error instanceof ApiError)) throw error;
        if (here) setFound(error);
      },
    );
    return () => {
      here = false;
    };
  }, [attempt]);

  return (
    <main className="page">
      <a href="#">Back to the map</a>
      <h1>Your profile</h1>
      {found === null && <p role="status">Opening your profile…</p>}
      {found instanceof ApiError && (
        <Problem
          error={found}
          retry={() => {
            setFound(null);
            setAttempt(attempt + 1);
          }}
        />
      )}
      {found !== null && !(found instanceof ApiError) && (
        <>
          <Picture
            profile={found}
            onChange={(picture) => {
              setFound({ ...found, picture });
            }}
          />
          <div className="settings">
            <Setting name="Personal details">
              <Personal profile={found} onSaved={setFound} />
            </Setting>
            {found.email && (
              <Setting name="Email address">
                <p>{found.email}</p>
              </Setting>
            )}
            <Setting name="Password">
              <Password profile={found} />
            </Setting>
          </div>
        </>
      )}
      <div className="settings">
        <Setting name="Sign out">
          <button type="button" onClick={signOut}>
            Sign out
          </button>
        </Setting>
        <Setting name="Delete account">
          <Deletion />
        </Setting>
      </div>
    </main>
  );
}

function Setting({ name, children }: { name: string; children: ReactNode }) {
  return (
    <section>
      <h2>{name}</h2>
      <div>{children}</div>
    </section>
  );
}

const fullName = ({ firstName, lastName }: Names) => `${firstName} ${lastName}`.trim();

/** Stands for a missing picture. */
function initials({ firstName, lastName, email }: Person): string {
  const letters = [firstName, lastName].map((name) => Array.from(name.trim())[0] ?? "").join("");
  return (letters || (email ?? "").slice(0, 1)).toUpperCase();
}

interface PictureProps {
  profile: Everything;
  onChange: (picture: string | null) => void;
}

function Picture({ profile, onChange }: PictureProps) {
  const { picture, email } = profile;
  const [state, setState] = useState<"open" | "saving" | ApiError>("open");
  const file = useRef<HTMLInputElement>(null);
  const name = fullName(profile);

  function save(next: Promise<string | null>) {
    setState("saving");
    next.then(savePicture).then(
      (saved) => {
        setState("open");
        onChange(saved.picture);
      },
      (error: unknown) => {
        if (!(error instanceof ApiError)) throw error;
        setState(error);
      },
    );
  }

  return (
    <>
      <div className="person">
        {picture ? (
          <img className="portrait" src={picture} alt="Your picture" />
        ) : (
          <span className="portrait" aria-hidden="true">
            {initials(profile)}
          </span>
        )}
        <div>
          {name && <strong>{name}</strong>}
          {email && <span>{email}</span>}
          <div className="choices">
            <button
              type="button"
              disabled={state === "saving"}
              onClick={() => {
                file.current?.click();
              }}
            >
              {state === "saving" ? "Saving…" : picture ? "Change picture" : "Add a picture"}
            </button>
            {picture && (
              <button
                type="button"
                disabled={state === "saving"}
                onClick={() => {
                  save(Promise.resolve(null));
                }}
              >
                Remove picture
              </button>
            )}
          </div>
          <input
            ref={file}
            type="file"
            accept="image/jpeg,image/png,image/webp"
            aria-label="Picture file"
            hidden
            onChange={(event) => {
              const chosen = event.target.files?.[0];
              event.target.value = ""; // so that the same file can be chosen again
              if (chosen) save(smallPicture(chosen));
            }}
          />
        </div>
      </div>
      {state instanceof ApiError && (
        <div role="alert" className="problem">
          <p>{state.message}</p>
        </div>
      )}
    </>
  );
}

type Fields = Record<keyof Names | keyof Details, string>;

const ROWS: {
  key: keyof Fields;
  label: string;
  autoComplete: string;
  type?: "date" | "tel";
  longest?: number;
}[] = [
  { key: "firstName", label: "First name", autoComplete: "given-name", longest: LONGEST_NAME },
  { key: "lastName", label: "Last name", autoComplete: "family-name", longest: LONGEST_NAME },
  { key: "birthday", label: "Birthday", autoComplete: "bday", type: "date" },
  { key: "phone", label: "Phone number", autoComplete: "tel", type: "tel", longest: 25 },
  { key: "city", label: "City", autoComplete: "address-level2", longest: 128 },
  { key: "state", label: "Province or state", autoComplete: "address-level1", longest: 128 },
  { key: "country", label: "Country", autoComplete: "country-name", longest: 128 },
];
const NAMES = ["firstName", "lastName"] as const;
const NEEDED = new Set<keyof Fields>(NAMES);
const DETAILS = ["birthday", "phone", "city", "state", "country"] as const;

function fieldsOf(profile: Everything): Fields {
  const { firstName, lastName, city, state, country, birthday, phone } = profile;
  const place = { city: city ?? "", state: state ?? "", country: country ?? "" };
  return { firstName, lastName, birthday: birthday ?? "", phone: phone ?? "", ...place };
}

/** An empty field removes what was there. */
function detailsOf({ birthday, phone, city, state, country }: Fields): Details {
  const place = { city: city || null, state: state || null, country: country || null };
  return { birthday: birthday || null, phone: phone || null, ...place };
}

/** Only text, until the user wants to change something. */
function Personal({
  profile,
  onSaved,
}: {
  profile: Everything;
  onSaved: (profile: Everything) => void;
}) {
  const [state, setState] = useState<"shown" | "editing" | "saved">("shown");
  const box = useRef<HTMLDivElement>(null);
  const moved = useRef(false);
  const values = fieldsOf(profile);

  // The button that was pressed is gone, so the keyboard goes on from what took its place.
  useEffect(() => {
    if (moved.current) box.current?.querySelector<HTMLElement>("input, button")?.focus();
  }, [state]);

  function go(next: typeof state) {
    moved.current = true;
    setState(next);
  }

  return (
    <div ref={box}>
      {state === "editing" ? (
        <PersonalForm
          before={values}
          onCancel={() => {
            go("shown");
          }}
          onSaved={(now) => {
            const { firstName, lastName } = now;
            onSaved({ ...profile, firstName, lastName, ...detailsOf(now) });
            go("saved");
          }}
        />
      ) : (
        <>
          <dl>
            {ROWS.map(({ key, label }) => (
              <div key={key}>
                <dt>{label}</dt>
                <dd className={values[key] ? undefined : "aside"}>
                  {key === "birthday" && values[key] ? day(values[key]) : values[key] || "Not added"}
                </dd>
              </div>
            ))}
          </dl>
          <button
            type="button"
            onClick={() => {
              go("editing");
            }}
          >
            Edit details
          </button>
        </>
      )}
      <p role="status">{state === "saved" ? "Saved." : ""}</p>
    </div>
  );
}

interface FormProps {
  before: Fields;
  onSaved: (now: Fields) => void;
  onCancel: () => void;
}

function PersonalForm({ before, onSaved, onCancel }: FormProps) {
  const [typed, setTyped] = useState(before);
  const changed = (...keys: (keyof Fields)[]) => keys.some((key) => typed[key] !== before[key]);
  const today = new Date().toISOString().slice(0, 10);

  async function save() {
    const now = Object.fromEntries(
      Object.entries(typed).map(([key, value]) => [key, value.trim()]),
    ) as Fields;
    // First ours, which can refuse a phone number. Then nothing is saved.
    if (changed(...DETAILS)) await saveDetails(detailsOf(now));
    if (changed(...NAMES)) await saveNames(now);
    onSaved(now);
  }

  return (
    <SaveForm
      button="Save changes"
      ready={!nameIsMissing(typed) && changed(...ROWS.map(({ key }) => key))}
      save={save}
      onCancel={onCancel}
    >
      {ROWS.map(({ key, label, autoComplete, type = "text", longest }) => (
        <label key={key}>
          <span>
            {label}
            {!NEEDED.has(key) && <span className="aside"> (optional)</span>}
          </span>
          <input
            type={type}
            required={NEEDED.has(key)}
            autoComplete={autoComplete}
            maxLength={longest}
            {...(type === "date" ? { min: "1900-01-01", max: today } : {})}
            {...(type === "tel"
              ? {
                  pattern: "\\s*\\+?[0-9 \\(\\).\\-]{5,25}",
                  title: "Only digits, spaces and + ( ) . -",
                }
              : {})}
            value={typed[key]}
            onChange={(event) => {
              setTyped({ ...typed, [key]: event.target.value });
            }}
          />
        </label>
      ))}
    </SaveForm>
  );
}

function Deletion() {
  const [state, setState] = useState<"closed" | "asking" | "kept">("closed");
  const [agreed, setAgreed] = useState(false);

  async function remove() {
    // Names first. When that fails nothing is lost, and trying again does both.
    await clearAccount();
    await deleteAccount();
    signOutForGood();
  }

  return (
    <>
      <p>
        This deletes your maps and your details, and signs you out. A map that is in progress stops.
      </p>
      {state === "asking" ? (
        <SaveForm
          button="Delete my account"
          busy="Deleting…"
          ready={agreed}
          save={remove}
          onCancel={() => {
            setAgreed(false);
            setState("kept");
          }}
        >
          <label className="choice">
            <input
              type="checkbox"
              autoFocus
              checked={agreed}
              onChange={(event) => {
                setAgreed(event.target.checked);
              }}
            />
            <span>I understand that this cannot be undone.</span>
          </label>
        </SaveForm>
      ) : (
        <button
          type="button"
          autoFocus={state === "kept"} // the button that was pressed is gone
          onClick={() => {
            setState("asking");
          }}
        >
          Delete account
        </button>
      )}
    </>
  );
}

function Password({ profile: { email, password, google } }: { profile: Person }) {
  if (google && !password) {
    return <p>You sign in with Google. Change your password in your Google account.</p>;
  }
  return (
    <>
      <button
        type="button"
        onClick={() => {
          signIn("password", email ?? undefined);
        }}
      >
        Change password
      </button>
      <p className="aside">
        On the next page, choose “Forgot password?”. You get a code by email, and then choose a new
        password.
      </p>
      {!password && (
        <p className="aside">
          If you sign in with Google, change your password in your Google account instead.
        </p>
      )}
    </>
  );
}
