import { request } from "./client";

/** What a user may add to their profile here (ADR 0037). All of it can be missing. */
export interface Details {
  birthday: string | null; // 1990-08-03
  phone: string | null;
  city: string | null;
  state: string | null; // or province
  country: string | null;
}

export interface Extras extends Details {
  /** A data URL. */
  picture: string | null;
}

export function loadExtras(): Promise<Extras> {
  return request({ path: "/profile" });
}

export function saveDetails(details: Details): Promise<Extras> {
  const { birthday, phone, city, state, country } = details;
  return request({ path: "/profile", body: { birthday, phone, city, state, country } });
}

/** Everything that TerraScan has of the user (ADR 0043). It cannot be undone. */
export function deleteAccount(): Promise<void> {
  return request({ path: "/account/delete", body: {} });
}

/** picture is a data URL of a JPEG. null removes it. */
export function savePicture(picture: string | null): Promise<Extras> {
  const jpeg = picture && picture.slice(picture.indexOf(",") + 1);
  return request({ path: "/profile/picture", body: { jpeg } });
}
