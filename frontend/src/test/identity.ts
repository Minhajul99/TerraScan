import type { Identity } from "../auth/session";

/** Stands in for Microsoft. value is the token, null for a visitor. */
export class FakeIdentity implements Identity {
  readonly asked: string[] = [];
  value: string | null;
  /** The token for the profile at Microsoft. Without it the names are not checked. */
  forProfile: string | null = null;

  constructor(value: string | null) {
    this.value = value;
  }

  start = () => Promise.resolve(this.value !== null);
  token = () => Promise.resolve(this.value);
  profileToken = () => Promise.resolve(this.forProfile);
  signIn = (how: string, email?: string) => {
    this.asked.push(email ? `${how} ${email}` : how);
    return Promise.resolve();
  };
  signOut = () => {
    this.asked.push("sign-out");
    return Promise.resolve();
  };
}
