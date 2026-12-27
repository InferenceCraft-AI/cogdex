/** Geometry for the square profile-photo crop. Distances are in CSS pixels of the
 * preview frame, except `sourceSquare`, which is in the image's own pixels. */

export const CROP_FRAME = 280;
export const OUTPUT_SIZE = 256;

export function coverScale(imgW: number, imgH: number, frame: number) {
  return Math.max(frame / imgW, frame / imgH);
}

export function displayedSize(imgW: number, imgH: number, frame: number, zoom: number) {
  const scale = coverScale(imgW, imgH, frame) * zoom;
  return { scale, width: imgW * scale, height: imgH * scale };
}

/** Keep the frame covered: the image can slide, but never far enough to show a gap. */
export function clampOffset(offset: number, displayed: number, frame: number) {
  return Math.min(0, Math.max(frame - displayed, offset));
}

export function centeredOffset(displayed: number, frame: number) {
  return (frame - displayed) / 2;
}

/** Change zoom while the point in the middle of the frame stays put. */
export function offsetForZoom(
  imgW: number,
  imgH: number,
  frame: number,
  offset: { x: number; y: number },
  fromZoom: number,
  toZoom: number,
) {
  const prev = displayedSize(imgW, imgH, frame, fromZoom);
  const next = displayedSize(imgW, imgH, frame, toZoom);
  const centerX = (frame / 2 - offset.x) / prev.scale;
  const centerY = (frame / 2 - offset.y) / prev.scale;
  return {
    x: clampOffset(frame / 2 - centerX * next.scale, next.width, frame),
    y: clampOffset(frame / 2 - centerY * next.scale, next.height, frame),
  };
}

/** The square of the original image currently visible in the frame. */
export function sourceSquare(
  imgW: number,
  imgH: number,
  frame: number,
  offset: { x: number; y: number },
  zoom: number,
) {
  const { scale } = displayedSize(imgW, imgH, frame, zoom);
  return { x: -offset.x / scale, y: -offset.y / scale, size: frame / scale };
}
