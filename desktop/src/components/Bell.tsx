import { useEffect, useRef, useState } from "react";
import { isNew, loadSeen, saveSeen, type BellItem } from "../bell";
import { Icon } from "./Icon";

const ICONS: Record<BellItem["kind"], string> = {
  expiry: "event",
  reviews: "fact_check",
  skipped: "error",
};

type Props = { items: BellItem[]; onOpenItem: (kind: BellItem["kind"]) => void };

/** What needs attention now. Every date, near or far, is under Expiry dates. */
export function Bell({ items, onOpenItem }: Props) {
  const [open, setOpen] = useState(false);
  const [seen, setSeen] = useState(loadSeen);
  // Opening marks everything as seen, but the dots stay until it is closed.
  const [fresh, setFresh] = useState<ReadonlySet<string>>(new Set());
  const ref = useRef<HTMLDivElement>(null);
  const unseen = items.filter((item) => isNew(item, seen));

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

  function toggle() {
    if (!open) {
      setFresh(new Set(unseen.flatMap((item) => item.keys)));
      setSeen(saveSeen(items));
    }
    setOpen(!open);
  }

  const label = unseen.length ? `Notifications, ${unseen.length} new` : "Notifications";
  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        title="Notifications"
        aria-label={label}
        aria-expanded={open}
        onClick={toggle}
        className={`relative flex h-9 w-9 items-center justify-center rounded-full transition hover:bg-surface-container-high ${
          open ? "bg-surface-container-high text-on-surface" : "text-on-surface-variant"
        }`}
      >
        <Icon name="notifications" filled={open} className="text-[22px]" />
        {unseen.length > 0 && (
          <span className="absolute -right-0.5 -top-0.5 flex h-[18px] min-w-[18px] items-center justify-center rounded-full bg-primary px-1 text-[11px] font-semibold text-on-primary">
            {unseen.length > 9 ? "9+" : unseen.length}
          </span>
        )}
      </button>
      {open && (
        <section
          aria-label="Notifications"
          className="absolute right-0 top-full z-40 mt-2 w-[360px] overflow-hidden rounded-2xl border border-outline-variant bg-surface-container shadow-xl"
        >
          <h2 className="px-4 pb-2 pt-3.5 text-[15px] font-semibold">Notifications</h2>
          {items.length ? (
            <ul className="max-h-[60vh] overflow-y-auto pb-2">
              {items.map((item) => (
                <li key={item.keys[0]}>
                  <button
                    type="button"
                    onClick={() => {
                      setOpen(false);
                      onOpenItem(item.kind);
                    }}
                    className="flex w-full items-start gap-3 px-4 py-2.5 text-left hover:bg-surface-container-high"
                  >
                    <Icon name={ICONS[item.kind]} className="mt-0.5 text-[20px] text-warn" />
                    <span className="min-w-0 flex-1">
                      <span className="block text-sm font-medium">{item.title}</span>
                      <span className="block text-xs text-on-surface-variant">{item.detail}</span>
                    </span>
                    {item.keys.some((key) => fresh.has(key)) && (
                      <span className="mt-1.5 h-2 w-2 shrink-0 rounded-full bg-primary">
                        <span className="sr-only">New</span>
                      </span>
                    )}
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <p className="px-4 pb-5 pt-1 text-sm text-on-surface-variant">
              Nothing needs you right now. Reminders about expiry dates appear here.
            </p>
          )}
        </section>
      )}
    </div>
  );
}
