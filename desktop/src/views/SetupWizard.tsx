import { useEffect, useRef, useState } from "react";
import { ApiError, fetchSetupStatus, prepareEngine } from "../api";
import { BrandMark } from "../components/BrandMark";
import { FolderNotice } from "../components/FolderNotice";
import { Icon } from "../components/Icon";
import { MacRequirementsNotice } from "../components/MacRequirementsNotice";
import { describeDownload, type Sample } from "../downloadProgress";
import { plural } from "../labels";
import type { SetupStatus } from "../types";

type StepState = "done" | "active" | "pending";

type Props = {
  status: SetupStatus | null;
  onStatus: (status: SetupStatus) => void;
  onAuthError: () => void;
  onClose: () => void;
  onStartIndexing: () => void;
  onBusy: (busy: boolean) => void;
};

export function SetupWizard({
  status,
  onStatus,
  onAuthError,
  onClose,
  onStartIndexing,
  onBusy,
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
      title:
        engineOk || status?.engine_installed ? "Starting Cogdex" : "Downloading Cogdex’s engine",
      subtitle: engineOk
        ? "Running only on this Mac"
        : status?.engine_installed
          ? "Almost there…"
          : busy
            ? "Downloading. This needs the internet once (about 180 MB)"
            : "A one-time download is needed",
      state: engineOk ? "done" : "active",
      badge: engineOk ? "Ready" : busy && !status?.engine_installed ? "Downloading" : undefined,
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

  useEffect(() => {
    onBusy(busy);
    return () => onBusy(false);
  }, [busy, onBusy]);

  // While the download runs, ask how far it has got.
  useEffect(() => {
    if (!busy) return;
    let stopped = false;
    const timer = window.setInterval(() => {
      fetchSetupStatus()
        .then((next) => {
          if (stopped) return;
          onStatus(next);
          setMessage(next.user_message || "");
        })
        .catch(() => {
          /* the next tick tries again */
        });
    }, 1000);
    return () => {
      stopped = true;
      window.clearInterval(timer);
    };
  }, [busy, onStatus]);

  const download = busy ? (status?.download ?? null) : null;
  // Where this download was when first seen, to work out its speed.
  const firstSample = useRef<Sample | null>(null);
  if (!download) firstSample.current = null;
  else if (
    firstSample.current?.step !== download.step ||
    download.received < firstSample.current.received ||
    download.idle_seconds >= 15
  )
    firstSample.current = { at: Date.now(), step: download.step, received: download.received };
  const bar = download && describeDownload(download, firstSample.current, Date.now());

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
            <StepRow
              key={key}
              {...step}
              stopped={!busy && !!failure}
              bar={download?.step === key && step.state === "active" ? bar : null}
            />
          ))}
        </div>

        {status?.sync_dir && (
          <FolderNotice
            syncDir={status.sync_dir}
            onChanged={() => void refresh().catch(() => undefined)}
          />
        )}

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
  bar,
}: {
  title: string;
  subtitle: string;
  state: StepState;
  badge?: string;
  stopped: boolean;
  bar: { percent: number | null; detail: string } | null;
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
        {bar && (
          <div className="mt-3 flex flex-col gap-1.5">
            <div
              role="progressbar"
              aria-label={title}
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={bar.percent ?? undefined}
              className="h-1.5 overflow-hidden rounded-full bg-outline-variant/30"
            >
              <div
                className={`h-full rounded-full bg-primary transition-[width] duration-1000 ease-linear ${
                  bar.percent === null ? "w-1/4 animate-pulse" : ""
                }`}
                style={bar.percent === null ? undefined : { width: `${bar.percent}%` }}
              />
            </div>
            <div className="flex justify-between gap-3 text-xs tabular-nums text-on-surface-variant">
              <span>{bar.detail}</span>
              {bar.percent !== null && <span>{bar.percent}%</span>}
            </div>
          </div>
        )}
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
