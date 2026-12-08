/** Crop a picture to its centre square and shrink it to `size` px, as WebP (JPEG where the browser cannot encode WebP).
 *  Keeps uploads small (a phone photo becomes ~20 KB) and drops the photo's metadata (EXIF: place, camera). */
export async function squareImage(file: File, size = 256): Promise<Blob> {
  const url = URL.createObjectURL(file);
  try {
    const img = await new Promise<HTMLImageElement>((resolve, reject) => {
      const i = new Image();
      i.onload = () => resolve(i);
      i.onerror = () => reject(new Error("not an image"));
      i.src = url;
    });
    const side = Math.min(img.naturalWidth, img.naturalHeight);
    if (!side) throw new Error("not an image");
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = Math.min(size, side);
    const ctx = canvas.getContext("2d");
    if (!ctx) throw new Error("no canvas");
    ctx.imageSmoothingQuality = "high";
    ctx.drawImage(img, (img.naturalWidth - side) / 2, (img.naturalHeight - side) / 2, side, side, 0, 0, canvas.width, canvas.height);
    const encode = (type: string) => new Promise<Blob | null>((r) => canvas.toBlob(r, type, 0.88));
    const webp = await encode("image/webp");
    const blob = webp?.type === "image/webp" ? webp : await encode("image/jpeg");
    if (!blob) throw new Error("could not encode");
    return blob;
  } finally {
    URL.revokeObjectURL(url);
  }
}
