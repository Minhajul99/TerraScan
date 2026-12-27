import type { Identity } from "../auth/session";

/** Stands in for Microsoft. value is the token, null for a visitor. */
export class FakeIdentity implements Identity {
  readonly asked: string[] = [];
  value: string | null;

  constructor(value: string | null) {
    this.value = value;
  }

  start = () => Promise.resolve(this.value !== null);
  token = () => Promise.resolve(this.value);
  signIn = (how: string) => {
    this.asked.push(how);
    return Promise.resolve();
  };
  signOut = () => {
    this.asked.push("sign-out");
    return Promise.resolve();
  };
}
