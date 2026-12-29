import * as client from "./client";
import { saveDetails, savePicture } from "./details";

jest.mock("./client");
const request = jest.mocked(client.request);

test("sends only the bytes of a picture, and null to remove it", async () => {
  await savePicture("data:image/jpeg;base64,/9j/4AAQ");
  expect(request).toHaveBeenLastCalledWith({ path: "/profile/picture", body: { jpeg: "/9j/4AAQ" } });
  await savePicture(null);
  expect(request).toHaveBeenLastCalledWith({ path: "/profile/picture", body: { jpeg: null } });
});

test("sends all details together, and nothing else", async () => {
  const body = { birthday: "1990-08-03", phone: null, city: "Gander", state: null, country: null };
  const more = { ...body, picture: null };
  await saveDetails(more);
  expect(request).toHaveBeenLastCalledWith({ path: "/profile", body });
});
