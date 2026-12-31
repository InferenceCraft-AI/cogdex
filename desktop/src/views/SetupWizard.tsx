import { useEffect, useState } from "react";
import { ApiError, fetchSetupStatus, prepareEngine } from "../api";
import { BrandMark } from "../components/BrandMark";
import { Icon } from "../components/Icon";
import { MacRequirementsNotice } from "../components/MacRequirementsNotice";
import { plural } from "../labels";
import type { SetupStatus } from "../types";

type StepState = "done" | "active" | "pending";

type Props = {
  status: SetupStatus | null;
  onStatus: (status: SetupStatus) => void;
  onAuthError: () => void;
  onClose: () => void;
  onStartIndexing: () => void;
};

export function SetupWizard({
  status,
  onStatus,
  onAuthError,
  onClose,
  onStartIndexing,
}: Props) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(status?.user_message ?? "");
  // Kept apart from `message`: the status refresh after a failure would replace it.
  const [failure, setFailure] = useState("");

  const engineOk = !!status?.ollama_reachable;
  const chatOk = !!status?.models.find((m) => m.role === "chat")?.present;
  const embedOk = !!status?.models.find((m) => m.role === "embedding")?.present;
  const ready = !!status?.engine_ready || (engineOk && chatOk && embedOk);

  const steps: {
    key: string;
    title: string;
    subtitle: string;
    state: StepState;
    badge?: string;
  }[] = [
    {
      key: "engine",
      title: "Starting Cogdex",
      subtitle: engineOk
        ? "Running only on this Mac"
        : busy
          ? "Downloading. This needs the internet once (about 180 MB)"
          : "A one-time download is needed",
      state: engineOk ? "done" : "active",
      badge: engineOk ? "Ready" : busy ? "Downloading" : undefined,
    },
    {
      key: "chat",
      title: "Downloading the assistant",
      subtitle: chatOk
        ? "Ready to answer from your files"
        : engineOk
          ? "About 2 GB, so this can take a while on slow internet"
          : "Waiting…",
      state: !engineOk ? "pending" : chatOk ? "done" : "active",
      badge: chatOk ? "Ready" : engineOk && busy ? "Downloading" : undefined,
    },
    {
      key: "embed",
      title: "Preparing document search",
      subtitle: embedOk
        ? "Ready to search your documents"
        : chatOk
          ? "Almost done…"
          : "Waiting…",
      state: !chatOk ? "pending" : embedOk ? "done" : "active",
      badge: embedOk ? "Ready" : chatOk && busy ? "Downloading" : undefined,
    },
    {
      key: "library",
      title: "Setting up your library",
      subtitle: status
        ? status.documents
          ? `${plural(status.documents, "document")} on this Mac`
          : "You can add documents next"
        : "Waiting…",
      state: !embedOk ? "pending" : "done",
      badge: embedOk ? "Ready" : undefined,
    },
  ];

  async function refresh() {
    const next = await fetchSetupStatus();
    onStatus(next);
    setMessage(next.user_message || "");
    return next;
  }

  async function runPrepare() {
    setBusy(true);
    setFailure("");
    try {
      const result = await prepareEngine();
      setMessage(result.message);
      await refresh();
    } catch (error) {
      if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
        onAuthError();
        return;
      }
      setFailure(error instanceof Error ? error.message : "Setup could not finish. Try again.");
      try {
        await refresh();
      } catch {
        /* status refresh is best-effort after a failed prepare */
      }
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    if (ready) return;
    void runPrepare();
    // First incomplete setup should start downloads on its own.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <div className="relative flex min-h-screen w-full items-center justify-center overflow-hidden p-4">
      <div className="relative z-10 flex w-full max-w-2xl flex-col gap-10 rounded-[10px] border border-outline-variant/20 bg-surface-container/60 p-10 shadow-2xl backdrop-blur-3xl">
        <div className="flex flex-col gap-2">
          <BrandMark className="mb-4 h-12 w-12" />
          <h1 className="text-[32px] font-semibold tracking-tight text-on-surface">
            Getting Cogdex ready
          </h1>
          <p className="text-base text-on-surface-variant">
            {(!failure && message) ||
              "This happens once. Your documents never leave this Mac."}
          </p>
          {failure && !ready && (
            <p
              role="alert"
              className="mt-2 rounded-lg border border-error/30 bg-error/10 px-4 py-3 text-sm text-on-surface"
            >
              {failure}
            </p>
          )}
        </div>

        <MacRequirementsNotice setupComplete={ready} className="-mt-4" />

        <div className="flex flex-col gap-4">
          {steps.map(({ key, ...step }) => (
            <StepRow key={key} {...step} stopped={!busy && !!failure} />
          ))}
        </div>

        <div className="flex items-center justify-between border-t border-outline-variant/10 pt-6">
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg px-4 py-2 text-sm text-on-surface-variant hover:text-on-surface"
          >
            I’ll finish later
          </button>
          <div className="flex items-center gap-2">
            {!ready && (
              <button
                type="button"
                disabled={busy}
                onClick={() => void runPrepare()}
                className="rounded-lg border border-outline-variant/20 px-5 py-2 text-sm text-on-surface hover:bg-surface-container-high disabled:opacity-50"
              >
                {busy ? "Working…" : "Try again"}
              </button>
            )}
            <button
              type="button"
              disabled={!ready}
              onClick={onStartIndexing}
              className={`flex items-center gap-2 rounded-lg px-10 py-2 text-lg font-medium transition ${
                ready
                  ? "bg-primary text-on-primary hover:opacity-90"
                  : "cursor-not-allowed bg-surface-variant text-on-surface-variant opacity-50"
              }`}
            >
              Start using Cogdex
              <Icon name="arrow_forward" />
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

function StepRow({
  title,
  subtitle,
  state,
  badge,
  stopped,
}: {
  title: string;
  subtitle: string;
  state: StepState;
  badge?: string;
  stopped: boolean;
}) {
  const shell =
    state === "active"
      ? "relative overflow-hidden border-outline-variant/20 bg-surface-container-highest shadow-md"
      : state === "done"
        ? "border-outline-variant/10 bg-surface-container-low shadow-inner"
        : "border-outline-variant/5 bg-surface-container-low opacity-60 shadow-inner";

  return (
    <div className={`flex items-center gap-4 rounded-lg border p-4 transition ${shell}`}>
      <div className="relative z-10 flex h-8 w-8 shrink-0 items-center justify-center">
        {state === "done" && (
          <div className="flex h-8 w-8 items-center justify-center rounded-full bg-primary-soft">
            <Icon name="check_circle" className="text-lg text-primary" filled />
          </div>
        )}
        {state === "active" && stopped && (
          <Icon name="error" className="text-2xl text-error" />
        )}
        {state === "active" && !stopped && (
          <div className="h-8 w-8 animate-spin rounded-full border-2 border-outline-variant/30 border-t-primary" />
        )}
        {state === "pending" && (
          <div className="flex h-8 w-8 items-center justify-center rounded-full bg-surface-variant">
            <Icon name="schedule" className="text-lg text-outline" />
          </div>
        )}
      </div>
      <div className="relative z-10 flex min-w-0 flex-1 flex-col">
        <span className="truncate text-lg font-medium text-on-surface">{title}</span>
        <span className="text-[13px] text-on-surface-variant">{subtitle}</span>
      </div>
      {badge && (
        <span
          className={`relative z-10 rounded-md px-2 py-1 text-[11px] tracking-wide ${
            state === "done"
              ? "bg-primary-soft text-primary"
              : "bg-primary/10 text-primary"
          }`}
        >
          {badge}
        </span>
      )}
    </div>
  );
}
