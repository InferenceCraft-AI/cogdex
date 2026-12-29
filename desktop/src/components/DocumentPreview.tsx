import { useEffect, useState } from "react";
import { fetchPage, fetchPreview } from "../api";
import { openOnMac } from "../files";
import { docTitle } from "../labels";
import type { DocumentPreviewInfo } from "../types";
import { Icon } from "./Icon";

type Props = {
  path: string;
  /** The passages an answer used, offered beside the page itself. */
  passages?: string;
  onClose: () => void;
  closeLabel?: string;
};

const TOOL =
  "flex h-8 w-8 items-center justify-center rounded-full text-on-surface-variant hover:bg-surface-container-high hover:text-on-surface disabled:opacity-30 disabled:hover:bg-transparent";

function problemText(error: unknown): string {
  return error instanceof Error && error.message ? error.message : "This file can’t be shown here.";
}

/** A document's own pages, to check an answer or a detail against. Nothing can be changed. */
export function DocumentPreview({ path, passages, onClose, closeLabel = "Close preview" }: Props) {
  const [info, setInfo] = useState<DocumentPreviewInfo | null>(null);
  const [page, setPage] = useState(1);
  const [picture, setPicture] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [zoomed, setZoomed] = useState(false);
  const [showPassages, setShowPassages] = useState(false);
  const name = path.split("/").pop() || path;

  useEffect(() => {
    let current = true;
    setInfo(null);
    setPage(1);
    setProblem(null);
    setZoomed(false);
    setShowPassages(false);
    fetchPreview(path)
      .then((found) => current && setInfo(found))
      .catch((error) => current && setProblem(problemText(error)));
    return () => {
      current = false;
    };
  }, [path]);

  const hasPages = info?.kind === "pages";

  useEffect(() => {
    if (!hasPages) return;
    let current = true;
    let url: string | null = null;
    fetchPage(path, page)
      .then((blob) => {
        if (!current) return;
        url = URL.createObjectURL(blob);
        setPicture(url);
      })
      .catch((error) => current && setProblem(problemText(error)));
    return () => {
      current = false;
      setPicture(null);
      if (url) URL.revokeObjectURL(url);
    };
  }, [path, page, hasPages]);

  const pages = info?.pages ?? 0;
  const text = showPassages || problem ? passages : info?.kind === "text" ? info.text : undefined;

  return (
    <section
      aria-label={`Preview of ${docTitle(name)}`}
      className="flex h-full min-h-0 w-full min-w-0 flex-col bg-surface-container-low"
    >
      <header className="flex items-center gap-1 border-b border-outline-variant/50 px-4 py-2">
        <h2 title={name} className="min-w-0 flex-1 truncate text-[13px] font-semibold">
          {docTitle(name)}
        </h2>
        {hasPages && !text && !problem && (
          <button
            type="button"
            title={zoomed ? "Fit to panel" : "Zoom in"}
            aria-label={zoomed ? "Fit to panel" : "Zoom in"}
            onClick={() => setZoomed((on) => !on)}
            className={TOOL}
          >
            <Icon name={zoomed ? "zoom_out" : "zoom_in"} className="text-[20px]" />
          </button>
        )}
        <button
          type="button"
          onClick={() => openOnMac(path)}
          className="shrink-0 rounded-full px-3 py-1.5 text-[13px] font-medium text-primary hover:bg-primary-soft"
        >
          Open file
        </button>
        <button type="button" title={closeLabel} aria-label={closeLabel} onClick={onClose} className={TOOL}>
          <Icon name="close" className="text-[20px]" />
        </button>
      </header>

      <div className="min-h-0 flex-1 overflow-auto p-4">
        {problem && (
          <p role="alert" className="mb-3 text-sm text-on-surface-variant">
            {problem}
            {passages ? " This is the text Cogdex read from it:" : ""}
          </p>
        )}
        {text !== undefined ? (
          <pre className="select-text whitespace-pre-wrap break-words font-sans text-[13px] leading-relaxed text-on-surface">
            {text || "There is no text in this file."}
          </pre>
        ) : picture ? (
          <img
            src={picture}
            alt={`Page ${page} of ${docTitle(name)}`}
            onClick={() => setZoomed((on) => !on)}
            className={`rounded-md bg-white shadow-md ${
              zoomed ? "w-[220%] max-w-none cursor-zoom-out" : "mx-auto max-h-full max-w-full cursor-zoom-in"
            }`}
          />
        ) : (
          !problem && (
            <p className="animate-pulse pt-10 text-center text-sm text-on-surface-variant">
              Opening the document…
            </p>
          )
        )}
      </div>

      {(pages > 1 || (passages && hasPages && !problem)) && (
        <footer className="flex min-h-12 items-center justify-between gap-3 border-t border-outline-variant/50 px-4 py-1.5 text-[13px] text-on-surface-variant">
          {pages > 1 && !text ? (
            <div className="flex items-center gap-1">
              <button
                type="button"
                aria-label="Previous page"
                disabled={page <= 1}
                onClick={() => setPage((n) => n - 1)}
                className={TOOL}
              >
                <Icon name="chevron_left" className="text-[20px]" />
              </button>
              <span className="tabular-nums">
                Page {page} of {pages}
              </span>
              <button
                type="button"
                aria-label="Next page"
                disabled={page >= pages}
                onClick={() => setPage((n) => n + 1)}
                className={TOOL}
              >
                <Icon name="chevron_right" className="text-[20px]" />
              </button>
            </div>
          ) : (
            <span />
          )}
          {passages && hasPages && !problem && (
            <button
              type="button"
              onClick={() => setShowPassages((on) => !on)}
              className="rounded-full px-3 py-1.5 font-medium text-primary hover:bg-primary-soft"
            >
              {showPassages ? "Show the page" : "Show the text Cogdex read"}
            </button>
          )}
        </footer>
      )}
    </section>
  );
}
