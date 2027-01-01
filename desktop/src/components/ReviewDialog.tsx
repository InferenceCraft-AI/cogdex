import { useEffect, useRef, useState } from "react";
import { confirmReview, dismissReview } from "../api";
import type { Review, ReviewField } from "../types";
import { docTitle, plural, sentence } from "../labels";
import { DocumentPreview } from "./DocumentPreview";

type DraftField = ReviewField & { keep: boolean };

/** Shown inside the dialog, beside what needs fixing. */
type Problem = { where: "subject" | "fields" | "request"; message: string };

type Props = {
  reviews: Review[];
  /** Put off with documents still to check. */
  onClose: () => void;
  /** Every document was checked. */
  onDone: () => void;
  onChanged: () => void;
  onToast: (message: string, kind?: "ok" | "bad") => void;
};

export function ReviewDialog({ reviews, onClose, onDone, onChanged, onToast }: Props) {
  const [queue, setQueue] = useState(reviews);
  const [shown, setShown] = useState(() => new Set(reviews.map((review) => review.id)));
  const current = queue[0];
  const [subject, setSubject] = useState(current?.subject ?? "");
  const [fields, setFields] = useState<DraftField[]>(
    () => current?.fields.map((field) => ({ ...field, keep: true })) ?? [],
  );
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<Problem | null>(null);
  const subjectRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    setSubject(current?.subject ?? "");
    setFields(current?.fields.map((field) => ({ ...field, keep: true })) ?? []);
    setProblem(null);
  }, [current]);

  // More can arrive while this is open: a folder is read one document at a time.
  // They go to the end, so the one being checked stays where it is.
  useEffect(() => {
    const arrived = reviews.filter((review) => !shown.has(review.id));
    if (!arrived.length) return;
    setShown(new Set([...shown, ...arrived.map((review) => review.id)]));
    setQueue((waiting) => [...waiting, ...arrived]);
  }, [reviews, shown]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !busy) onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [busy, onClose]);

  const finished = !current;
  useEffect(() => {
    if (finished) onDone();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [finished]);

  if (!current) {
    return null;
  }

  const chosen = fields.filter((field) => field.keep && field.object.trim());

  function finish() {
    setQueue((waiting) => waiting.slice(1));
    onChanged();
  }

  async function onSave() {
    if (!current) return;
    if (!subject.trim()) {
      setProblem({ where: "subject", message: "Add a name first, so Cogdex knows who or what these belong to." });
      subjectRef.current?.focus();
      return;
    }
    if (!chosen.length) {
      setProblem({ where: "fields", message: "Keep at least one detail, or choose Don’t save." });
      return;
    }
    setProblem(null);
    setBusy(true);
    try {
      const saved = await confirmReview(
        current.id,
        subject.trim(),
        chosen.map(({ predicate, object }) => ({ predicate, object: object.trim() })),
      );
      onToast(`Saved ${plural(saved.facts.length, "detail")} for ${subject.trim()}`);
      finish();
    } catch (error) {
      setProblem({ where: "request", message: error instanceof Error ? error.message : "Couldn’t save. Try again." });
    } finally {
      setBusy(false);
    }
  }

  async function onDiscard() {
    if (!current) return;
    setProblem(null);
    setBusy(true);
    try {
      await dismissReview(current.id);
      onToast("Nothing was saved");
      finish();
    } catch (error) {
      setProblem({ where: "request", message: error instanceof Error ? error.message : "That didn’t work. Try again." });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="fixed inset-0 z-[180] flex items-center justify-center bg-black/60 p-6">
      <div className="flex h-[88vh] max-h-[860px] w-full max-w-6xl overflow-hidden rounded-2xl border border-outline-variant/20 bg-surface-container shadow-2xl">
        <div className="flex w-[460px] shrink-0 flex-col">
          <div className="border-b border-outline-variant/10 px-6 py-4">
            <div className="flex items-start justify-between gap-4">
              <div>
                <h3 className="text-lg font-semibold text-on-surface">Check these details</h3>
                <p className="mt-1 text-sm text-on-surface-variant">
                  {docTitle(current.name)} · {current.kind_label}
                  {shown.size > 1 ? ` · ${shown.size - queue.length + 1} of ${shown.size}` : ""}
                </p>
              </div>
            </div>
            <p className="mt-3 text-sm text-on-surface-variant">
              Compare them with the document and fix anything that’s wrong. Nothing is saved until you choose Save.
            </p>
          </div>

          <div className="flex-1 space-y-4 overflow-y-auto px-6 py-5">
            <label className="block">
              <span className="mb-1.5 block text-xs font-medium text-on-surface-variant">
                Who or what is this about?
              </span>
              <input
                ref={subjectRef}
                value={subject}
                placeholder="e.g. Maya Rivera"
                aria-invalid={problem?.where === "subject"}
                aria-describedby={problem?.where === "subject" ? "review-problem" : undefined}
                onChange={(event) => {
                  setSubject(event.target.value);
                  setProblem(null);
                }}
                className={`h-11 w-full rounded-lg border bg-surface-container-highest/50 px-3 text-sm text-on-surface outline-none ${
                  problem?.where === "subject"
                    ? "border-error"
                    : "border-outline-variant/20 focus:border-outline"
                }`}
              />
              {problem?.where === "subject" && <ProblemText message={problem.message} />}
            </label>

            <div className="space-y-2">
              {fields.map((field, fieldIndex) => (
                <label
                  key={`${field.predicate}-${fieldIndex}`}
                  className={`flex items-center gap-3 rounded-xl border px-3 py-2 ${
                    field.keep
                      ? "border-outline-variant/15 bg-surface-container-high/40"
                      : "border-transparent bg-transparent opacity-50"
                  }`}
                >
                  <input
                    type="checkbox"
                    checked={field.keep}
                    onChange={() => {
                      setFields((prev) =>
                        prev.map((item, i) => (i === fieldIndex ? { ...item, keep: !item.keep } : item)),
                      );
                      setProblem(null);
                    }}
                    className="accent-primary"
                  />
                  <span className="w-[140px] shrink-0 text-xs text-on-surface-variant">
                    {sentence(field.predicate, current.kind_label)}
                  </span>
                  <input
                    value={field.object}
                    disabled={!field.keep}
                    onChange={(event) => {
                      setFields((prev) =>
                        prev.map((item, i) =>
                          i === fieldIndex ? { ...item, object: event.target.value } : item,
                        ),
                      );
                      setProblem(null);
                    }}
                    className="h-9 min-w-0 flex-1 rounded-md border border-outline-variant/15 bg-surface-container-lowest px-2 text-sm text-on-surface outline-none focus:border-outline disabled:opacity-60"
                  />
                </label>
              ))}
            </div>
            {problem?.where === "fields" && <ProblemText message={problem.message} />}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-outline-variant/10 bg-surface-container-low px-6 py-4">
            {problem?.where === "request" && (
              <div className="w-full">
                <ProblemText message={problem.message} />
              </div>
            )}
            <button
              type="button"
              disabled={busy}
              onClick={() => void onDiscard()}
              className="text-sm text-on-surface-variant hover:text-error disabled:opacity-50"
            >
              Don’t save
            </button>
            <div className="flex gap-2">
              <button
                type="button"
                disabled={busy}
                onClick={onClose}
                className="rounded-lg border border-outline-variant/30 px-4 py-2 text-sm text-on-surface hover:bg-surface-variant/40 disabled:opacity-50"
              >
                Not now
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => void onSave()}
                className="rounded-lg bg-primary px-4 py-2 text-sm font-medium text-on-primary hover:opacity-90 disabled:opacity-50"
              >
                {busy ? "Saving…" : "Save"}
              </button>
            </div>
          </div>
        </div>
        <div className="min-w-0 flex-1 border-l border-outline-variant/50">
          <DocumentPreview path={current.path} closeLabel="Not now" onClose={onClose} />
        </div>
      </div>
    </div>
  );
}

function ProblemText({ message }: { message: string }) {
  return (
    <span id="review-problem" role="alert" className="mt-1.5 block text-sm text-error">
      {message}
    </span>
  );
}
