import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import {
  CROP_FRAME,
  OUTPUT_SIZE,
  centeredOffset,
  clampOffset,
  displayedSize,
  offsetForZoom,
  sourceSquare,
} from "../photoCrop";

type Props = {
  file: File;
  onCancel: () => void;
  onUse: (photo: string) => Promise<void>;
};

export function PhotoCropDialog({ file, onCancel, onUse }: Props) {
  const [url, setUrl] = useState<string | null>(null);
  const [img, setImg] = useState<{ w: number; h: number } | null>(null);
  const [zoom, setZoom] = useState(1);
  const [offset, setOffset] = useState({ x: 0, y: 0 });
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const drag = useRef<{ px: number; py: number; ox: number; oy: number } | null>(null);
  const imageRef = useRef<HTMLImageElement>(null);
  const zoomRef = useRef(1);

  useEffect(() => {
    setImg(null);
    setError(null);
    setZoom(1);
    zoomRef.current = 1;
    const next = URL.createObjectURL(file);
    setUrl(next);
    return () => URL.revokeObjectURL(next);
  }, [file]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !saving) onCancel();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onCancel, saving]);

  function onLoad() {
    const el = imageRef.current;
    if (!el) return;
    const w = el.naturalWidth;
    const h = el.naturalHeight;
    const shown = displayedSize(w, h, CROP_FRAME, 1);
    setImg({ w, h });
    zoomRef.current = 1;
    setZoom(1);
    setOffset({
      x: centeredOffset(shown.width, CROP_FRAME),
      y: centeredOffset(shown.height, CROP_FRAME),
    });
  }

  function moveBy(dx: number, dy: number, origin: { x: number; y: number }) {
    if (!img) return;
    const shown = displayedSize(img.w, img.h, CROP_FRAME, zoomRef.current);
    setOffset({
      x: clampOffset(origin.x + dx, shown.width, CROP_FRAME),
      y: clampOffset(origin.y + dy, shown.height, CROP_FRAME),
    });
  }

  function onZoom(next: number) {
    if (!img) return;
    const from = zoomRef.current;
    zoomRef.current = next;
    setOffset((current) => offsetForZoom(img.w, img.h, CROP_FRAME, current, from, next));
    setZoom(next);
  }

  async function usePhoto() {
    const el = imageRef.current;
    if (!el || !img || saving) return;
    const source = sourceSquare(img.w, img.h, CROP_FRAME, offset, zoom);
    const canvas = document.createElement("canvas");
    canvas.width = OUTPUT_SIZE;
    canvas.height = OUTPUT_SIZE;
    const ctx = canvas.getContext("2d");
    if (!ctx) {
      setError("Couldn't read that photo.");
      return;
    }
    ctx.drawImage(el, source.x, source.y, source.size, source.size, 0, 0, OUTPUT_SIZE, OUTPUT_SIZE);
    setSaving(true);
    setError(null);
    try {
      await onUse(canvas.toDataURL("image/jpeg", 0.82));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't save that photo");
      setSaving(false);
    }
  }

  const shown = img ? displayedSize(img.w, img.h, CROP_FRAME, zoom) : null;

  return createPortal(
    <div
      className="fixed inset-0 z-[200] flex items-center justify-center bg-black/60 p-6"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget && !saving) onCancel();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="crop-title"
        className="w-full max-w-sm rounded-2xl border border-outline-variant/20 bg-surface-container p-6 shadow-2xl"
      >
        <h3 id="crop-title" className="text-lg font-semibold text-on-surface">
          Crop photo
        </h3>
        <p className="mt-1 text-sm text-on-surface-variant">
          Drag to move it. The circle is what shows on the button.
        </p>

        <div
          className="relative mx-auto mt-5 h-[280px] w-[280px] cursor-grab overflow-hidden rounded-full bg-surface-container-lowest active:cursor-grabbing"
          style={{ touchAction: "none" }}
          onPointerDown={(event) => {
            if (!img) return;
            event.currentTarget.setPointerCapture(event.pointerId);
            drag.current = { px: event.clientX, py: event.clientY, ox: offset.x, oy: offset.y };
          }}
          onPointerMove={(event) => {
            const start = drag.current;
            if (!start) return;
            moveBy(event.clientX - start.px, event.clientY - start.py, { x: start.ox, y: start.oy });
          }}
          onPointerUp={() => {
            drag.current = null;
          }}
        >
          {url && (
            <img
              ref={imageRef}
              src={url}
              alt=""
              draggable={false}
              onLoad={onLoad}
              onError={() => setError("Couldn't read that photo.")}
              className="pointer-events-none absolute max-w-none select-none"
              style={
                shown
                  ? {
                      width: shown.width,
                      height: shown.height,
                      transform: `translate(${offset.x}px, ${offset.y}px)`,
                    }
                  : { visibility: "hidden" }
              }
            />
          )}
        </div>

        <label className="mt-5 block">
          <span className="mb-1.5 block text-xs text-on-surface-variant">Zoom</span>
          <input
            type="range"
            min={1}
            max={3}
            step={0.01}
            value={zoom}
            disabled={!img || saving}
            aria-label="Zoom"
            onChange={(event) => onZoom(Number(event.target.value))}
            className="w-full accent-white"
          />
        </label>

        {error && <p className="mt-3 text-sm text-error">{error}</p>}

        <div className="mt-5 flex justify-end gap-2">
          <button
            type="button"
            disabled={saving}
            onClick={onCancel}
            className="rounded-lg border border-outline-variant/30 px-4 py-2 text-sm text-on-surface disabled:opacity-50"
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={!img || saving}
            onClick={() => void usePhoto()}
            className="rounded-lg bg-primary px-4 py-2 text-sm font-medium text-on-primary disabled:opacity-50"
          >
            {saving ? "Saving…" : "Use photo"}
          </button>
        </div>
      </div>
    </div>,
    document.body,
  );
}
