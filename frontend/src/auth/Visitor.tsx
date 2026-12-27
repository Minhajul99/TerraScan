import { MAX_AREA_KM2 } from "../area/size";
import { FIRST_YEAR } from "../fires/FirePicker";
import { MapView } from "../map/MapView";
import { Sheet } from "../Sheet";
import { signIn } from "./session";

const OPTIONS = [
  {
    name: "Choose a fire",
    text: `Pick a known fire in Canada, from ${String(FIRST_YEAR)} on. Its area and dates are filled in for you.`,
  },
  {
    name: "Draw an area",
    text: `Draw a box or a free shape around the burned ground, up to ${String(MAX_AREA_KM2)} km².`,
  },
  {
    name: "Map the burn",
    text: "See how badly each place burned, next to a photo from before the fire.",
  },
  {
    name: "Find buildings and roads",
    text: "See which ones are likely affected. Only you can open your results.",
  },
  {
    name: "Follow the recovery",
    text: "See how green the ground is again in each summer after the fire.",
  },
];

interface Props {
  /** It is not known yet whether somebody is signed in. */
  starting: boolean;
  notice: string | null;
}

/**
 * The page without an account. It asks our API nothing. The locks only show what an account is
 * for: the API itself refuses every request without a sign-in.
 */
export function Visitor({ starting, notice }: Props) {
  return (
    <Sheet
      step={null}
      map={<MapView outline={null} focus={null} />}
      panel={
        starting ? (
          <p role="status">Opening TerraScan…</p>
        ) : (
          <section aria-labelledby="visitor">
            {notice && (
              <div role="alert" className="problem">
                <p>{notice}</p>
              </div>
            )}
            <h2 id="visitor">See what a wildfire burned</h2>
            <p>TerraScan makes burn maps from satellite images. These options need an account.</p>
            <ul className="options">
              {OPTIONS.map(({ name, text }) => (
                <li key={name}>
                  <details name="options">
                    <summary>
                      <Lock />
                      {name}
                    </summary>
                    <p>{text}</p>
                  </details>
                </li>
              ))}
            </ul>
            <div className="action join">
              <button
                type="button"
                className="main"
                onClick={() => {
                  signIn("sign-up");
                }}
              >
                Create a free account
              </button>
              <button
                type="button"
                onClick={() => {
                  signIn();
                }}
              >
                Sign in
              </button>
            </div>
          </section>
        )
      }
    />
  );
}

function Lock() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden>
      <path d="M8 11V8a4 4 0 0 1 8 0v3" />
      <rect x="5" y="11" width="14" height="9" rx="2" />
    </svg>
  );
}
