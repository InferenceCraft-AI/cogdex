import { useState, type ReactNode } from "react";
import { AddDocuments } from "../components/AddDocuments";
import { GroupFilter } from "../components/GroupFilter";
import { Icon } from "../components/Icon";
import { openOnMac } from "../files";
import { DOC_GROUPS, addedDate, docGroup, docTitle, folderName, plural, shortenHome } from "../labels";
import type { DocumentRow, SkippedFile } from "../types";
import { CARD, PAGE } from "../ui";

type Props = {
  documents: DocumentRow[];
  skipped: SkippedFile[];
  syncDir: string | null;
  folderMissing: boolean;
  folderNotice: ReactNode;
  adding: boolean;
  pendingReviews: number;
  onAdd: (kind: "files" | "folder") => void;
  onOpenReviews: () => void;
  /** The document in the preview panel, if any. */
  previewing: string | null;
  onPreview: (path: string) => void;
};

export function DocumentsView({
  documents,
  skipped,
  syncDir,
  folderMissing,
  folderNotice,
  adding,
  pendingReviews,
  onAdd,
  onOpenReviews,
  previewing,
  onPreview,
}: Props) {
  const [filter, setFilter] = useState("");
  const words = filter.toLowerCase().split(/\s+/).filter(Boolean);
  const groups = DOC_GROUPS.map((group) => ({
    ...group,
    count: documents.filter((doc) => docGroup(doc.name).id === group.id).length,
  })).filter((group) => group.count > 0);
  const [chosen, setChosen] = useState<string | null>(null);
  // A group whose last document has gone must not leave the list empty.
  const selected = groups.length > 1 ? (groups.find((group) => group.id === chosen) ?? null) : null;
  const shown = documents.filter((doc) => {
    if (selected && docGroup(doc.name).id !== selected.id) return false;
    const text = `${docTitle(doc.name)} ${doc.name} ${docGroup(doc.name).label}`.toLowerCase();
    return words.every((word) => text.includes(word));
  });

  return (
    <div className={PAGE}>
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-[22px] font-semibold tracking-tight">Documents</h1>
          {syncDir && !folderNotice && (
            <p className="mt-1 text-sm text-on-surface-variant">
              Your Cogdex folder is{" "}
              <button
                type="button"
                onClick={() => openOnMac(syncDir)}
                className="font-medium text-primary hover:underline"
              >
                {shortenHome(syncDir)}
              </button>
              . Cogdex reads the files you put there.
            </p>
          )}
        </div>
        <AddDocuments adding={adding} onAdd={onAdd} />
      </header>

      {folderNotice}
      {folderMissing && !folderNotice && (
        <section role="status" className="rounded-[10px] bg-warn-soft px-5 py-4 text-sm">
          <h2 className="font-semibold">Your Cogdex folder is missing or empty</h2>
          <p className="mt-1 text-on-surface-variant">
            Nothing was removed from Cogdex. If you moved the folder, choose its new place in
            Settings. If it is on another disk, connect it. If you emptied it on purpose, choose
            Forget all documents in Settings.
          </p>
        </section>
      )}

      {pendingReviews > 0 && (
        <button
          type="button"
          onClick={onOpenReviews}
          className="flex items-center gap-3 rounded-[10px] border border-outline-variant/70 bg-surface-container-lowest px-4 py-2 text-left text-sm"
        >
          <Icon name="fact_check" className="text-[22px] text-warn" />
          <span className="flex-1 font-semibold">
            Check the details from {plural(pendingReviews, "document")}
          </span>
          <span className="font-semibold text-warn">Check now</span>
        </button>
      )}

      {skipped.length > 0 && (
        <section aria-label="Files Cogdex couldn't read" className={`${CARD} p-5`}>
          <h2 className="text-[15px] font-semibold">
            {plural(skipped.length, "file")} couldn’t be read
          </h2>
          <p className="mt-1 text-[13px] text-on-surface-variant">
            For a locked PDF, open it in Preview and choose File → Print → Save as PDF to make an
            unlocked copy.
          </p>
          <ul className="mt-3 max-h-60 divide-y divide-outline-variant/50 overflow-y-auto">
            {skipped.map((file) => (
              <li key={file.path} title={file.path} className="flex justify-between gap-4 py-2 text-[13px]">
                <span className="min-w-0 break-words font-medium">{file.name}</span>
                <span className="shrink-0 text-error">{file.reason}</span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {documents.length > 0 && (
        <label className={`${CARD} flex items-center gap-3 px-4 focus-within:border-primary`}>
          <Icon name="search" className="text-[20px] text-on-surface-variant" />
          <input
            id="document-search"
            type="search"
            value={filter}
            onChange={(event) => setFilter(event.target.value)}
            aria-label="Find a document by name"
            placeholder="Find a document by name…"
            className="h-8 w-full bg-transparent text-sm outline-none placeholder:text-on-surface-variant"
          />
        </label>
      )}

      {groups.length > 1 && (
        <GroupFilter
          groups={groups}
          total={documents.length}
          selected={selected?.id ?? null}
          onSelect={setChosen}
        />
      )}

      {!shown.length && (
        <p className={`${CARD} p-8 text-center text-sm text-on-surface-variant`}>
          {documents.length
            ? `No document ${selected ? `in ${selected.label} ` : ""}is named “${filter.trim()}”.`
            : `No documents yet. Choose Add documents, drag files onto this window, or put them in your ${
                syncDir ? folderName(syncDir) : "Cogdex"
              } folder.`}
        </p>
      )}

      {DOC_GROUPS.map((group) => {
        const items = shown.filter((doc) => docGroup(doc.name).id === group.id);
        if (!items.length) return null;
        return (
          <section key={group.id}>
            <h2 className="mb-2 flex items-center gap-2 text-[15px] font-semibold">
              <Icon name={group.icon} className="text-[20px] text-primary" />
              {group.label}
              <span className="font-normal text-on-surface-variant">{items.length}</span>
            </h2>
            <ul className={`${CARD} divide-y divide-outline-variant/50 overflow-hidden`}>
              {items.map((doc) => (
                <li key={doc.path}>
                  <button
                    type="button"
                    title={doc.name}
                    aria-expanded={previewing === doc.path}
                    onClick={() => onPreview(doc.path)}
                    className={`group flex w-full items-center gap-4 px-5 py-[7px] text-left ${
                      previewing === doc.path ? "bg-primary-soft" : "hover:bg-surface-container-high/60"
                    }`}
                  >
                    <span className="min-w-0 flex-1 truncate text-sm font-medium">
                      {docTitle(doc.name)}
                    </span>
                    <span className="text-xs text-on-surface-variant">
                      Added {addedDate(doc.indexed_at)}
                    </span>
                    <Icon
                      name="chevron_right"
                      className="text-[18px] text-on-surface-variant opacity-0 group-hover:opacity-100"
                    />
                  </button>
                </li>
              ))}
            </ul>
          </section>
        );
      })}
    </div>
  );
}
