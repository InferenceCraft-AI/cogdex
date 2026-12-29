import { useEffect, useRef, useState, type ReactNode } from "react";

export type ConfirmRequest = {
  title: string;
  message: ReactNode;
  confirmLabel: string;
  /** When set, the confirm button stays disabled until this word is typed. */
  typeToConfirm?: string;
  onConfirm: () => void;
};

type Props = {
  request: ConfirmRequest | null;
  onClose: () => void;
};

export function ConfirmDialog({ request, onClose }: Props) {
  const [typed, setTyped] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);
  const confirmRef = useRef<HTMLButtonElement>(null);

  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  const confirmActionRef = useRef<() => void>(() => {});

  // Keyed on the request alone: parents re-render on background polling, and a
  // fresh onClose each time must not wipe what the user has typed.
  useEffect(() => {
    setTyped("");
    if (!request) return;
    (request.typeToConfirm ? inputRef : confirmRef).current?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        closeRef.current();
        return;
      }
      // A focused button handles Enter itself, so Enter on Cancel cancels.
      if (event.key === "Enter" && !(event.target instanceof HTMLButtonElement)) {
        event.preventDefault();
        confirmActionRef.current();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [request]);

  if (!request) return null;

  const word = request.typeToConfirm;
  const ready = !word || typed.trim().toLowerCase() === word.toLowerCase();

  function confirm() {
    if (!request || !ready) return;
    onClose();
    request.onConfirm();
  }
  confirmActionRef.current = confirm;

  return (
    <div
      className="fixed inset-0 z-[200] flex items-center justify-center bg-black/60 p-6"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="confirm-title"
        className="w-full max-w-md overflow-hidden rounded-2xl border border-outline-variant/20 bg-surface-container shadow-2xl"
      >
        <div className="px-6 pb-4 pt-5">
          <h3 id="confirm-title" className="text-lg font-semibold text-on-surface [overflow-wrap:anywhere]">
            {request.title}
          </h3>
          <div className="mt-2 text-sm leading-relaxed text-on-surface-variant">
            {request.message}
          </div>
          {word && (
            <label className="mt-4 block">
              <span className="mb-1.5 block text-sm text-on-surface-variant">
                Type <span className="font-mono font-semibold text-on-surface">{word}</span> to
                continue
              </span>
              <input
                ref={inputRef}
                value={typed}
                onChange={(event) => setTyped(event.target.value)}
                autoComplete="off"
                autoCorrect="off"
                autoCapitalize="off"
                spellCheck={false}
                className="h-11 w-full rounded-lg border border-outline-variant/20 bg-surface-container-highest/50 px-3 font-mono text-sm text-on-surface outline-none focus:border-outline"
              />
            </label>
          )}
        </div>
        <div className="flex justify-end gap-2 border-t border-outline-variant/10 bg-surface-container-low px-6 py-4">
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-outline-variant/30 px-4 py-2 text-sm text-on-surface hover:bg-surface-variant/40"
          >
            Cancel
          </button>
          <button
            ref={confirmRef}
            type="button"
            disabled={!ready}
            onClick={confirm}
            className="rounded-lg bg-error-container px-4 py-2 text-sm font-medium text-on-surface hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-40"
          >
            {request.confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
