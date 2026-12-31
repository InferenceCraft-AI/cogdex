import { useState, type FormEvent, type ReactNode } from "react";
import { AddDocuments } from "../components/AddDocuments";
import { ExpiryRow } from "../components/ExpiryTimeline";
import { Icon } from "../components/Icon";
import { openOnMac } from "../files";
import { addedDate, docGroup, docTitle, folderName, plural } from "../labels";
import { suggestions } from "../suggestions";
import type { Library } from "../types";
import { CARD, PAGE } from "../ui";
import { groupFacts, PersonAvatar } from "./PeopleView";

type Props = {
  library: Library;
  ready: boolean;
  adding: boolean;
  syncDir: string | null;
  folderNotice: ReactNode;
  pendingReviews: number;
  onAsk: (question: string) => void;
  onAdd: (kind: "files" | "folder") => void;
  onOpenReviews: () => void;
  onNavigate: (view: "documents" | "people" | "reminders" | "settings") => void;
  previewing: string | null;
  onPreview: (path: string) => void;
};

function greeting() {
  const hour = new Date().getHours();
  if (hour < 5) return "Hello";
  if (hour < 12) return "Good morning";
  return hour < 18 ? "Good afternoon" : "Good evening";
}

export function HomeView({
  library,
  ready,
  adding,
  syncDir,
  folderNotice,
  pendingReviews,
  onAsk,
  onAdd,
  onOpenReviews,
  onNavigate,
  previewing,
  onPreview,
}: Props) {
  const [question, setQuestion] = useState("");
  const { documents, facts, alerts, skipped } = library;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (question.trim()) onAsk(question.trim());
  }

  if (!documents.length && !facts.length) {
    return (
      <div className={PAGE}>
        <header className="pt-8 text-center">
          <h1 className="text-[32px] font-semibold tracking-tight">Welcome to Cogdex</h1>
          <p className="mx-auto mt-3 max-w-[480px] text-base text-on-surface-variant">
            Add your important documents, then ask for any detail in them. Everything stays on this
            Mac.
          </p>
        </header>
        <section className={`${CARD} mx-auto flex w-full max-w-[560px] flex-col items-center gap-5 p-10 text-center`}>
          <span className="flex h-14 w-14 items-center justify-center rounded-[10px] bg-primary-soft text-primary">
            <Icon name="note_add" className="text-[22px]" />
          </span>
          <div>
            <h2 className="text-lg font-semibold">Start with one or two documents</h2>
            <p className="mt-1.5 text-sm leading-relaxed text-on-surface-variant">
              A passport, an insurance card or a lease works well. PDFs, photos, scans, Word
              and Excel files are all fine. Your originals are not moved or changed.
            </p>
          </div>
          <AddDocuments adding={adding} onAdd={onAdd} />
          {syncDir && !folderNotice && (
            <p className="text-[13px] leading-relaxed text-on-surface-variant">
              Or put files in your <strong className="font-semibold text-on-surface">{folderName(syncDir)}</strong>{" "}
              folder and Cogdex reads them on its own.{" "}
              <button
                type="button"
                onClick={() => openOnMac(syncDir)}
                className="font-medium text-primary hover:underline"
              >
                Show in Finder
              </button>
            </p>
          )}
        </section>
        {folderNotice && <div className="mx-auto w-full max-w-[560px]">{folderNotice}</div>}
      </div>
    );
  }

  // Recently expired first, because those still need doing; then what comes next.
  const recent = alerts.filter((a) => a.days_left < 0 && a.days_left >= -90);
  const upcoming = alerts.filter((a) => a.days_left >= 0);
  const next = [...recent, ...upcoming].slice(0, 4);
  const people = groupFacts(facts).slice(0, 6);

  return (
    <div className={PAGE}>
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-[22px] font-semibold tracking-tight">{greeting()}</h1>
          <p className="mt-1 text-sm text-on-surface-variant">
            {plural(documents.length, "document")}, private to this Mac.
          </p>
        </div>
        <AddDocuments adding={adding} onAdd={onAdd} />
      </header>

      <section>
        <form
          onSubmit={submit}
          className={`${CARD} flex items-center gap-3 p-2 pl-5 focus-within:border-primary`}
        >
          <Icon name="search" className="text-[22px] text-on-surface-variant" />
          <input
            autoFocus
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            aria-label="Ask about your documents"
            placeholder="Ask about your documents…"
            className="h-8 min-w-0 flex-1 bg-transparent text-base outline-none placeholder:text-on-surface-variant"
          />
          <button
            type="submit"
            aria-label="Ask"
            disabled={!question.trim() || !ready}
            className="flex h-8 items-center rounded-lg bg-primary px-5 text-sm font-semibold text-on-primary transition hover:opacity-90 disabled:opacity-40"
          >
            Ask
          </button>
        </form>
        {ready ? (
          <div className="mt-3 flex flex-wrap gap-2">
            {suggestions(library).map((text) => (
              <button
                key={text}
                type="button"
                onClick={() => onAsk(text)}
                className="rounded-full border border-outline-variant px-3.5 py-1.5 text-[13px] text-on-surface-variant transition hover:border-primary hover:text-primary"
              >
                {text}
              </button>
            ))}
          </div>
        ) : (
          <p className="mt-3 text-[13px] text-on-surface-variant">
            Cogdex is still getting ready to answer questions.{" "}
            <button type="button" className="text-primary underline" onClick={() => onNavigate("settings")}>
              See progress
            </button>
          </p>
        )}
      </section>

      {(pendingReviews > 0 || skipped.length > 0) && (
        <section className="flex flex-col gap-3">
          {pendingReviews > 0 && (
            <Notice
              icon="fact_check"
              title={`Check the details from ${plural(pendingReviews, "document")}`}
              text="Cogdex found details like a passport or policy number. Save them once they look right."
              action="Check now"
              onClick={onOpenReviews}
            />
          )}
          {skipped.length > 0 && (
            <Notice
              icon="error"
              title={`${plural(skipped.length, "file")} couldn’t be read`}
              text="See which ones, and why."
              action="Show"
              onClick={() => onNavigate("documents")}
            />
          )}
        </section>
      )}

      <div className="grid gap-6 lg:grid-cols-[3fr_2fr]">
        <Panel title="Expiry dates" action="See all" onAction={() => onNavigate("reminders")}>
          {next.length ? (
            <ul className="divide-y divide-outline-variant/50">
              {next.map((alert) => (
                <ExpiryRow key={alert.path} alert={alert} previewing={previewing} onPreview={onPreview} />
              ))}
            </ul>
          ) : (
            <p className="px-5 pb-5 text-sm text-on-surface-variant">
              Nothing is expiring soon. Dates appear here when a document has one.
            </p>
          )}
        </Panel>

        <Panel title="Saved details" action="See all" onAction={() => onNavigate("people")}>
          {people.length ? (
            <ul className="px-2 pb-2">
              {people.map(([name, items]) => (
                <li key={name}>
                  <button
                    type="button"
                    onClick={() => onNavigate("people")}
                    className="flex w-full items-center gap-3 rounded-lg px-3 py-2 text-left hover:bg-surface-container-high"
                  >
                    <PersonAvatar name={name} />
                    <span className="min-w-0 flex-1 truncate text-sm font-medium">{docTitle(name)}</span>
                    <span className="text-xs text-on-surface-variant">
                      {plural(items.length, "detail")}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <p className="px-5 pb-5 text-sm leading-relaxed text-on-surface-variant">
              Save things worth remembering, like a blood type or a member number.
            </p>
          )}
        </Panel>
      </div>

      {documents.length > 0 && (
        <Panel title="Recently added" action="See all" onAction={() => onNavigate("documents")}>
          <ul className="px-2 pb-2">
            {documents.slice(0, 5).map((doc) => (
              <li key={doc.path}>
                <button
                  type="button"
                  title={doc.name}
                  aria-expanded={previewing === doc.path}
                  onClick={() => onPreview(doc.path)}
                  className={`flex w-full items-center gap-3 rounded-lg px-3 py-2 text-left ${
                    previewing === doc.path ? "bg-primary-soft" : "hover:bg-surface-container-high"
                  }`}
                >
                  <Icon name={docGroup(doc.name).icon} className="text-[20px] text-primary" />
                  <span className="min-w-0 flex-1 truncate text-sm font-medium">{docTitle(doc.name)}</span>
                  <span className="text-xs text-on-surface-variant">{addedDate(doc.indexed_at)}</span>
                </button>
              </li>
            ))}
          </ul>
        </Panel>
      )}
    </div>
  );
}

function Panel({
  title,
  action,
  onAction,
  children,
}: {
  title: string;
  action: string;
  onAction: () => void;
  children: React.ReactNode;
}) {
  return (
    <section className={CARD}>
      <div className="flex items-center justify-between px-5 pb-3 pt-4">
        <h2 className="text-[15px] font-semibold">{title}</h2>
        <button type="button" onClick={onAction} className="text-[13px] text-primary hover:underline">
          {action}
        </button>
      </div>
      {children}
    </section>
  );
}

function Notice({
  icon,
  title,
  text,
  action,
  onClick,
}: {
  icon: string;
  title: string;
  text: string;
  action: string;
  onClick: () => void;
}) {
  return (
    <div
      title={text}
      className="flex items-center gap-3 rounded-[10px] border border-outline-variant/70 bg-surface-container-lowest px-4 py-2"
    >
      <Icon name={icon} className="text-[22px] text-warn" />
      <div className="min-w-0 flex-1">
        <p className="text-sm font-semibold">{title}</p>
      </div>
      <button
        type="button"
        onClick={onClick}
        className="shrink-0 text-sm font-semibold text-warn hover:underline"
      >
        {action}
      </button>
    </div>
  );
}
