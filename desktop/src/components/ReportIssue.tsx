import { getVersion } from "@tauri-apps/api/app";
import { useState } from "react";
import { copyDiagnostics, openMailto } from "../api";
import { SUPPORT_EMAIL, canEmailDiagnostics, diagnosticsMailto } from "../support";
import { Icon } from "./Icon";

type Props = {
  className?: string;
  onCopied?: (message: string) => void;
  onEmailFailed?: () => void;
};

export function ReportIssue({ className = "", onCopied, onEmailFailed }: Props) {
  const [open, setOpen] = useState(false);
  const [state, setState] = useState<"idle" | "sending" | "sent" | "failed">("idle");
  const showEmail = canEmailDiagnostics();

  async function emailReport() {
    setState("sending");
    try {
      await copyDiagnostics();
      if (showEmail) {
        const version = await getVersion();
        await openMailto(diagnosticsMailto(version));
        setState("sent");
        onCopied?.("Report copied. Paste it into the Mail draft.");
      } else {
        setState("sent");
        onCopied?.("Report copied. Paste it into a message to whoever gave you Cogdex.");
      }
    } catch {
      setState("failed");
      onEmailFailed?.();
    }
  }

  return (
    <div className={className}>
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-expanded={open}
        className="flex w-full items-center justify-between gap-4 py-4 text-left"
      >
        <span className="flex items-center gap-2 text-sm font-medium text-on-surface">
          <Icon name="bug_report" className="text-primary" />
          Report a problem
        </span>
        <Icon
          name={open ? "expand_less" : "expand_more"}
          className="text-xl text-on-surface-variant"
        />
      </button>
      {open && (
        <div className="flex flex-col gap-4 pb-6 sm:flex-row sm:items-end sm:justify-between">
          <p className="text-sm text-on-surface-variant sm:max-w-xl">
            {state === "failed" ? (
              <>
                Couldn&apos;t prepare the report. The logs are in ~/Library/Logs/Cogdex
                {showEmail ? (
                  <>
                    , or email{" "}
                    <span className="font-mono text-on-surface">{SUPPORT_EMAIL}</span> yourself.
                  </>
                ) : (
                  "."
                )}
              </>
            ) : showEmail ? (
              <>
                Copies a technical report for you to email to{" "}
                <span className="font-medium text-on-surface">{SUPPORT_EMAIL}</span>. It can include
                file names, so look through it before you send it.
              </>
            ) : (
              <>
                Copies a technical report you can send to whoever gave you Cogdex. It can include file
                names, so look through it before you send it.
              </>
            )}
          </p>
          <button
            type="button"
            disabled={state === "sending"}
            onClick={() => void emailReport()}
            className="flex flex-shrink-0 items-center gap-2 self-start rounded-lg border border-outline-variant/20 bg-surface-variant px-4 py-2 text-sm text-on-surface hover:bg-surface-container-high disabled:opacity-50 sm:self-auto"
          >
            <Icon name="mail" className="text-sm" />
            {state === "sending" ? "Preparing…" : state === "sent" ? "Sent to Mail" : "Email"}
          </button>
        </div>
      )}
    </div>
  );
}
