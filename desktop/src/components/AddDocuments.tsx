import { useEffect, useRef, useState } from "react";
import { PRIMARY } from "../ui";
import { Icon } from "./Icon";

type Props = { adding: boolean; onAdd: (kind: "files" | "folder") => void };

export function AddDocuments({ adding, onAdd }: Props) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const close = (event: MouseEvent | KeyboardEvent) => {
      const dismiss =
        event instanceof KeyboardEvent
          ? event.key === "Escape"
          : !ref.current?.contains(event.target as Node);
      if (dismiss) setOpen(false);
    };
    window.addEventListener("mousedown", close);
    window.addEventListener("keydown", close);
    return () => {
      window.removeEventListener("mousedown", close);
      window.removeEventListener("keydown", close);
    };
  }, [open]);

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        disabled={adding}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
        className={PRIMARY}
      >
        <Icon name={adding ? "hourglass_empty" : "add"} className="text-[20px]" />
        {adding ? "Reading…" : "Add documents"}
      </button>
      {open && (
        <div
          role="menu"
          className="absolute right-0 top-full z-30 mt-2 w-52 overflow-hidden rounded-lg border border-outline-variant bg-surface-container py-1 text-left shadow-xl"
        >
          {(
            [
              ["files", "note_add", "Choose files…"],
              ["folder", "create_new_folder", "Choose a folder…"],
            ] as const
          ).map(([kind, icon, text]) => (
            <button
              key={kind}
              type="button"
              role="menuitem"
              onClick={() => {
                setOpen(false);
                onAdd(kind);
              }}
              className="flex w-full items-center gap-3 px-4 py-2.5 text-left text-sm hover:bg-surface-container-high"
            >
              <Icon name={icon} className="text-[18px] text-on-surface-variant" />
              {text}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
