import { openUrl } from "@tauri-apps/plugin-opener";
import { useState, type ReactNode } from "react";
import { BrandMark } from "./BrandMark";

// Bump with the "Version" line on cogdex.app/terms.html so everyone accepts the new text.
export const TERMS_VERSION = "1";
const TERMS_URL = "https://cogdex.app/terms.html";
const KEY = "cogdex.termsAccepted";

const POINTS = [
  "Cogdex is a free beta, provided as is, without any warranty.",
  "Your documents, chats and saved memory stay on this Mac — they are not uploaded. After setup, Cogdex stays offline unless you check for updates in Setup.",
  "Cogdex does not encrypt its database. Your Mac's login and FileVault protect it, and Time Machine backs it up.",
  "Answers and expiry reminders can be wrong. Check the original document before relying on it, especially for travel, visas, insurance, tax and medical matters.",
  "Cogdex is not legal, medical, financial or immigration advice.",
  "Cogdex answers with Qwen 3.5 and searches with EmbeddingGemma 2, both open models under the Apache License 2.0.",
];

export function termsAccepted(): boolean {
  return localStorage.getItem(KEY) === TERMS_VERSION;
}

export function openTerms() {
  openUrl(TERMS_URL).catch(() => window.open(TERMS_URL, "_blank"));
}

export function TermsGate({ children }: { children: ReactNode }) {
  const [accepted, setAccepted] = useState(termsAccepted);

  if (accepted) return <>{children}</>;

  return (
    <div className="flex min-h-full items-center justify-center bg-surface p-6 text-on-surface">
      <div className="w-full max-w-xl rounded-2xl border border-outline-variant/20 bg-surface-container shadow-2xl">
        <div className="px-8 pb-6 pt-8">
          <BrandMark className="mb-5 h-10 w-10" />
          <h1 className="text-2xl font-semibold">Before you start</h1>
          <p className="mt-2 text-sm text-on-surface-variant">
            Please read and accept the Cogdex Terms of Use. The main points:
          </p>
          <ul className="mt-5 flex flex-col gap-3 text-sm leading-relaxed text-on-surface">
            {POINTS.map((point) => (
              <li key={point} className="flex gap-3">
                <span className="mt-[7px] h-1.5 w-1.5 flex-shrink-0 rounded-full bg-primary" />
                {point}
              </li>
            ))}
          </ul>
          <button
            type="button"
            onClick={openTerms}
            className="mt-5 text-sm text-secondary underline underline-offset-4 hover:opacity-80"
          >
            Read the full Terms of Use
          </button>
        </div>
        <div className="flex items-center justify-between gap-4 border-t border-outline-variant/10 bg-surface-container-low px-8 py-4">
          <p className="text-xs text-on-surface-variant">If you don’t agree, quit Cogdex (⌘Q).</p>
          <button
            type="button"
            autoFocus
            onClick={() => {
              localStorage.setItem(KEY, TERMS_VERSION);
              setAccepted(true);
            }}
            className="rounded-lg bg-primary px-5 py-2.5 text-sm font-medium text-on-primary hover:bg-primary-container"
          >
            Accept and continue
          </button>
        </div>
      </div>
    </div>
  );
}
