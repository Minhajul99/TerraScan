import { signIn, signOut, useSession } from "./session";

/** Sign in or out, in the header. Nothing while there is no sign-in at all. */
export function Account() {
  const { state } = useSession();
  if (state !== "in" && state !== "out") return null;
  const signedIn = state === "in";
  return (
    <div className="account">
      <button
        type="button"
        onClick={() => {
          if (signedIn) signOut();
          else signIn();
        }}
      >
        {signedIn ? "Sign out" : "Sign in"}
      </button>
    </div>
  );
}
