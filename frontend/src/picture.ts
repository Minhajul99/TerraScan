import { ApiError } from "./api/client";

const SIDE = 256;
const QUALITY = 0.85;

/**
 * A small square JPEG from the middle of a picture, as a data URL. It is drawn again, so hidden
 * details of the file, such as where the photo was taken, are left behind (ADR 0037).
 */
export async function smallPicture(file: Blob): Promise<string> {
  let image: ImageBitmap;
  try {
    image = await createImageBitmap(file);
  } catch {
    throw new ApiError("not_a_picture", "This file cannot be used. Choose a JPEG or PNG picture.");
  }
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = SIDE;
  const pen = canvas.getContext("2d");
  if (!pen) throw new ApiError("not_a_picture", "This browser cannot prepare the picture.");
  const side = Math.min(image.width, image.height);
  pen.fillStyle = "#fff"; // behind a picture that is see-through
  pen.fillRect(0, 0, SIDE, SIDE);
  pen.imageSmoothingQuality = "high";
  pen.drawImage(
    image,
    (image.width - side) / 2,
    (image.height - side) / 2,
    side,
    side,
    0,
    0,
    SIDE,
    SIDE,
  );
  image.close();
  return canvas.toDataURL("image/jpeg", QUALITY);
}
