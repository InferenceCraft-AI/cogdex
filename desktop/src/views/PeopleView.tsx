import { useState } from "react";
import { deleteFact, rememberFact } from "../api";
import { ConfirmDialog, type ConfirmRequest } from "../components/ConfirmDialog";
import { Icon } from "../components/Icon";
import { docTitle, initials, niceDate, sentence } from "../labels";
import type { FactRow } from "../types";
import { CARD, PAGE, PRIMARY, SECONDARY } from "../ui";

/** Facts by who or what they are about, most details first. */
export function groupFacts(facts: FactRow[]): [string, FactRow[]][] {
  const groups = new Map<string, FactRow[]>();
  for (const fact of facts) {
    const key = [...groups.keys()].find((k) => k.toLowerCase() === fact.subject.toLowerCase());
    groups.set(key ?? fact.subject, [...(groups.get(key ?? fact.subject) ?? []), fact]);
  }
  return [...groups].sort((a, b) => b[1].length - a[1].length || a[0].localeCompare(b[0]));
}

const NOT_A_PERSON = /insur|card|policy|bank|car\b|house|home|visa|passport/i;

export function PersonAvatar({ name }: { name: string }) {
  const letters = NOT_A_PERSON.test(name) ? "" : initials(name);
  return (
    <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-primary-soft text-[13px] font-semibold text-primary">
      {letters || <Icon name="description" className="text-[18px]" />}
    </span>
  );
}

const FIELD =
  "h-8 w-full rounded-lg border border-outline-variant bg-surface-container-lowest px-3.5 text-sm outline-none placeholder:text-on-surface-variant/70 focus:border-primary";

type Props = {
  facts: FactRow[];
  onChanged: () => Promise<void>;
  onToast: (message: string, kind?: "ok" | "bad") => void;
};

export function PeopleView({ facts, onChanged, onToast }: Props) {
  const [open, setOpen] = useState(false);
  const [about, setAbout] = useState("");
  const [label, setLabel] = useState("");
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState<ConfirmRequest | null>(null);

  async function run(work: () => Promise<unknown>, done: string) {
    setBusy(true);
    try {
      await work();
      await onChanged();
      onToast(done);
      return true;
    } catch (error) {
      onToast(error instanceof Error ? error.message : "That didn’t work. Try again.", "bad");
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function save() {
    if (!about.trim() || !label.trim() || !value.trim()) {
      onToast("Fill in all three boxes", "bad");
      return;
    }
    const saved = await run(
      () => rememberFact(about.trim(), label.trim(), value.trim()),
      `Saved for ${about.trim()}`,
    );
    if (saved) {
      setLabel("");
      setValue("");
    }
  }

  return (
    <div className={PAGE}>
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-[22px] font-semibold tracking-tight">Saved details</h1>
          <p className="mt-1 max-w-[560px] text-sm text-on-surface-variant">
            Details you checked or typed in yourself. Cogdex uses them when it answers.
          </p>
        </div>
        <button type="button" onClick={() => setOpen((v) => !v)} className={open ? SECONDARY : PRIMARY}>
          <Icon name={open ? "close" : "add"} className="text-[20px]" />
          {open ? "Close" : "Add a detail"}
        </button>
      </header>

      {open && (
        <form
          className={`${CARD} grid gap-4 p-5 sm:grid-cols-[1fr_1fr_1fr_auto] sm:items-end`}
          onSubmit={(event) => {
            event.preventDefault();
            if (!busy) void save();
          }}
        >
          {(
            [
              ["Who or what is it about?", "Maya", about, setAbout],
              ["What is it?", "Blood type", label, setLabel],
              ["The detail", "O positive", value, setValue],
            ] as const
          ).map(([title, example, current, set]) => (
            <label key={title} className="block">
              <span className="mb-1.5 block text-xs font-medium text-on-surface-variant">{title}</span>
              <input
                value={current}
                onChange={(event) => set(event.target.value)}
                placeholder={`e.g. ${example}`}
                className={FIELD}
              />
            </label>
          ))}
          <button type="submit" disabled={busy} className={`${PRIMARY} h-8`}>
            Save
          </button>
        </form>
      )}

      {!facts.length && (
        <p className={`${CARD} p-8 text-center text-sm leading-relaxed text-on-surface-variant`}>
          Nothing saved yet. Add something you often need, like a blood type or a member number.
        </p>
      )}

      <div className="grid items-start gap-5 lg:grid-cols-2">
        {groupFacts(facts).map(([name, items]) => (
          <section key={name} className={`${CARD} overflow-hidden`}>
            <div className="flex items-center gap-3 px-5 py-4">
              <PersonAvatar name={name} />
              <h2 className="min-w-0 truncate text-[15px] font-semibold">{docTitle(name)}</h2>
            </div>
            <dl className="divide-y divide-outline-variant/50 border-t border-outline-variant/50">
              {items.map((fact) => (
                <div key={fact.id} className="group flex items-center gap-3 px-5 py-2.5">
                  <dt className="w-[38%] shrink-0 text-[13px] text-on-surface-variant">
                    {sentence(fact.predicate)}
                  </dt>
                  <dd className="min-w-0 flex-1 select-text break-words text-sm font-medium">
                    {niceDate(fact.object)}
                  </dd>
                  <RowButton
                    icon="content_copy"
                    label={`Copy ${fact.predicate}`}
                    onClick={() =>
                      void navigator.clipboard
                        .writeText(fact.object)
                        .then(() => onToast("Copied"))
                        .catch(() => onToast("Couldn’t copy that", "bad"))
                    }
                  />
                  <RowButton
                    icon="delete"
                    label={`Remove ${fact.predicate}`}
                    onClick={() =>
                      setConfirming({
                        title: "Remove this saved detail?",
                        message: `${sentence(fact.predicate)} for ${docTitle(name)} will be removed. Your documents are not changed.`,
                        confirmLabel: "Remove",
                        onConfirm: () =>
                          void run(() => deleteFact(fact.id), `Removed ${fact.predicate}`),
                      })
                    }
                  />
                </div>
              ))}
            </dl>
          </section>
        ))}
      </div>

      <ConfirmDialog request={confirming} onClose={() => setConfirming(null)} />
    </div>
  );
}

function RowButton({ icon, label, onClick }: { icon: string; label: string; onClick: () => void }) {
  return (
    <button
      type="button"
      title={label}
      aria-label={label}
      onClick={onClick}
      className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-on-surface-variant opacity-0 transition hover:bg-surface-container-high hover:text-on-surface focus:opacity-100 group-hover:opacity-100"
    >
      <Icon name={icon} className="text-[16px]" />
    </button>
  );
}
