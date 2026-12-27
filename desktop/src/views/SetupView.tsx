import { open, save } from "@tauri-apps/plugin-dialog";
import { useEffect, useState, type ReactNode } from "react";
import {
  ApiError,
  erasePersonalData,
  exportMemory,
  fetchSetupStatus,
  setSyncFolder,
} from "../api";
import { checkForAppUpdate } from "../appUpdate";
import { ConfirmDialog, type ConfirmRequest } from "../components/ConfirmDialog";
import { Icon } from "../components/Icon";
import { MacRequirementsNotice } from "../components/MacRequirementsNotice";
import { ReportIssue } from "../components/ReportIssue";
import { openTerms } from "../components/TermsGate";
import { SUPPORT_EMAIL } from "../support";
import type { SetupStatus } from "../types";

type Props = {
  status: SetupStatus | null;
  onStatus: (status: SetupStatus) => void;
  onAuthError: () => void;
  onToast: (message: string, kind?: "ok" | "bad") => void;
  onOpenWizard: () => void;
};

function shortenHome(path: string) {
  return path.replace(/^\/Users\/[^/]+/, "~");
}

export function SetupView({
  status,
  onStatus,
  onAuthError,
  onToast,
  onOpenWizard,
}: Props) {
  const [loading, setLoading] = useState(false);
  const [changing, setChanging] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [checkingUpdate, setCheckingUpdate] = useState(false);
  const [confirming, setConfirming] = useState<ConfirmRequest | null>(null);

  async function checkUpdates() {
    setCheckingUpdate(true);
    try {
      const result = await checkForAppUpdate();
      if (result === "dev") {
        onToast("Update checks are off in the development build");
      } else if (result === "current") {
        onToast("You're on the latest version");
      } else if (result === "available") {
        onToast("An update is available");
      } else {
        onToast("Couldn't check for updates. Check your connection and try again.", "bad");
      }
    } finally {
      setCheckingUpdate(false);
    }
  }
  async function changeFolder() {
    const folder = await open({
      directory: true,
      multiple: false,
      defaultPath: status?.sync_dir,
      title: "Choose the folder Cogdex should watch",
    });
    if (!folder || folder === status?.sync_dir) return;
    setChanging(true);
    try {
      const saved = await setSyncFolder(folder);
      onStatus(await fetchSetupStatus());
      onToast(
        `Now watching ${shortenHome(saved.sync_dir)}. Its files are being read in the background.`,
      );
    } catch (error) {
      if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
        onAuthError();
      }
      onToast(error instanceof Error ? error.message : "Couldn't change the folder", "bad");
    } finally {
      setChanging(false);
    }
  }

  async function exportSaved() {
    const path = await save({
      defaultPath: "Cogdex-memory.csv",
      filters: [{ name: "CSV", extensions: ["csv"] }],
    });
    if (!path) return;
    setExporting(true);
    try {
      const saved = await exportMemory(path);
      onToast(
        saved.facts
          ? `Saved ${saved.facts} detail${saved.facts === 1 ? "" : "s"} to ${shortenHome(saved.path)}`
          : "Saved an empty memory file",
      );
    } catch (error) {
      if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
        onAuthError();
      }
      onToast(error instanceof Error ? error.message : "Couldn't export memory", "bad");
    } finally {
      setExporting(false);
    }
  }

  function askErase() {
    setConfirming({
      title: "Delete everything Cogdex saved?",
      message:
        "Documents, Memory, chats, and your photo will be removed from this Mac. Your files in the watched folder stay. The downloaded engine stays, so you will not set it up again.",
      confirmLabel: "Delete everything",
      typeToConfirm: "delete",
      onConfirm: () =>
        void (async () => {
          try {
            await erasePersonalData();
            window.dispatchEvent(new Event("cogdex-data-erased"));
            onStatus(await fetchSetupStatus());
            onToast("Cogdex data deleted");
          } catch (error) {
            if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
              onAuthError();
            }
            onToast(error instanceof Error ? error.message : "Couldn't delete Cogdex data", "bad");
          }
        })(),
    });
  }

  async function refresh() {
    setLoading(true);
    try {
      onStatus(await fetchSetupStatus());
    } catch (error) {
      if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
        onAuthError();
      }
      onToast(error instanceof Error ? error.message : "Failed to load setup", "bad");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (!status) void refresh();
  }, []);

  const chat = status?.models.find((m) => m.role === "chat");
  const embed = status?.models.find((m) => m.role === "embedding");
  const setupComplete =
    !!status?.engine_ready || (!!status?.ollama_reachable && !!chat?.present && !!embed?.present);

  return (
    <div className="mx-auto flex w-full max-w-[1200px] flex-col gap-6 px-6 py-10">
      <div className="mb-2 flex flex-col">
        <h1 className="mb-2 text-[32px] font-semibold tracking-tight text-on-surface">Setup</h1>
        <p className="max-w-[600px] text-base text-on-surface-variant">
          Cogdex runs only on this Mac. Nothing you index is sent to the cloud.
        </p>
      </div>

      <MacRequirementsNotice setupComplete={setupComplete} />

      <div className="rounded-2xl border border-outline-variant/20 bg-surface-container/60 p-10 shadow-2xl backdrop-blur-3xl">
        <h2 className="mb-4 flex items-center gap-2 text-lg font-medium text-on-surface">
          <Icon name="dns" className="text-primary" />
          Private engine
        </h2>
        <div className="flex flex-col gap-2">
          <Row
            icon="power"
            label="Engine"
            right={
              <Pill ok={!!status?.ollama_reachable}>
                {status?.ollama_reachable ? "Ready" : status ? "Not ready" : "…"}
              </Pill>
            }
          />
          <Divider />
          <Row
            icon="chat"
            label="Assistant"
            right={
              <Pill ok={!!chat?.present}>
                {chat?.present ? "Ready" : status?.ollama_reachable ? "Downloading" : "Waiting"}
              </Pill>
            }
          />
          <Divider />
          <Row
            icon="memory"
            label="Document search"
            right={
              <Pill ok={!!embed?.present}>
                {embed?.present ? "Ready" : chat?.present ? "Downloading" : "Waiting"}
              </Pill>
            }
          />
        </div>
        {status?.user_message && (
          <p className="mt-4 text-sm text-on-surface-variant">{status.user_message}</p>
        )}
      </div>

      <div className="grid grid-cols-1 gap-6 md:grid-cols-2">
        <div className="flex flex-col justify-between rounded-2xl border border-outline-variant/20 bg-surface-container/60 p-10 shadow-2xl">
          <div>
            <h2 className="mb-4 flex items-center gap-2 text-lg font-medium text-on-surface">
              <Icon name="dns" className="text-primary" />
              Your files
            </h2>
            <p className="mb-4 text-[11px] uppercase tracking-wider text-on-surface-variant">
              Folder Cogdex watches
            </p>
            <div className="mb-3 break-all rounded-lg border border-outline-variant/10 bg-surface-container-lowest p-4 text-[13px] text-on-surface shadow-inner">
              {status ? shortenHome(status.sync_dir) : "—"}
            </div>
            <p className="mb-6 text-sm text-on-surface-variant">
              Files added here are indexed automatically; deleted ones are removed. For files
              elsewhere, use Ingest.
            </p>
          </div>
          <button
            type="button"
            disabled={changing || !status}
            onClick={() => void changeFolder()}
            className="flex items-center gap-1 self-start rounded-lg border border-outline-variant/20 bg-surface-variant px-4 py-2 text-sm text-on-surface hover:bg-surface-container-high disabled:opacity-50"
          >
            <Icon name="folder_open" className="text-sm" />
            {changing ? "Switching…" : "Change folder"}
          </button>
        </div>

        <div className="flex flex-col justify-between rounded-2xl border border-outline-variant/20 bg-surface-container/60 p-10 shadow-2xl">
          <div>
            <h2 className="mb-4 flex items-center gap-2 text-lg font-medium text-on-surface">
              <Icon name="dns" className="text-primary" />
              Library
            </h2>
            <p className="mb-4 text-[11px] uppercase tracking-wider text-on-surface-variant">
              Stored only on this Mac
            </p>
            <div className="mb-4 flex items-center gap-3 rounded-lg border border-outline-variant/10 bg-surface-container-lowest p-4 shadow-inner">
              <Icon name="storage" className="text-primary" />
              <div>
                <div className="text-[13px] text-on-surface">Private index</div>
                <div className="text-xs text-on-surface-variant">Stays on this Mac</div>
              </div>
            </div>
          </div>
        </div>
      </div>

      <div className="mt-2 flex flex-wrap items-center justify-center gap-3">
        <button
          type="button"
          onClick={onOpenWizard}
          className="flex items-center gap-2 rounded-lg border border-outline-variant/20 bg-surface-variant px-5 py-2.5 text-sm text-on-surface hover:bg-surface-container-high"
        >
          <Icon name="magic_button" className="text-sm" />
          Finish setup
        </button>
        <button
          type="button"
          disabled={loading}
          onClick={() => void refresh()}
          className="flex items-center gap-2 rounded-lg border border-outline-variant/20 bg-surface-container-high px-8 py-2.5 text-sm text-on-surface hover:bg-surface-variant disabled:opacity-50"
        >
          <Icon name="refresh" className="text-sm" />
          {loading ? "Refreshing…" : "Refresh status"}
        </button>
        <button
          type="button"
          disabled={checkingUpdate}
          onClick={() => void checkUpdates()}
          className="flex items-center gap-2 rounded-lg border border-outline-variant/20 bg-surface-container-high px-5 py-2.5 text-sm text-on-surface hover:bg-surface-variant disabled:opacity-50"
        >
          <Icon name="system_update_alt" className="text-sm" />
          {checkingUpdate ? "Checking…" : "Check for updates"}
        </button>
      </div>

      <div className="rounded-2xl border border-outline-variant/20 bg-surface-container/60 p-10 shadow-2xl">
        <h2 className="mb-1 flex items-center gap-2 text-lg font-medium text-on-surface">
          <Icon name="database" className="text-primary" />
          Your data
        </h2>
        <p className="mb-5 text-sm text-on-surface-variant">
          Stored only on this Mac, without encryption. Your Mac’s login and FileVault protect it.
        </p>
        <div className="flex flex-col">
          <DataRow
            title="Export memory"
            detail="Save what Cogdex remembers as a spreadsheet file."
          >
            <button
              type="button"
              disabled={exporting}
              onClick={() => void exportSaved()}
              className={ROW_BUTTON}
            >
              {exporting ? "Saving…" : "Export"}
            </button>
          </DataRow>
          <Divider />
          <DataRow
            title="Delete all Cogdex data"
            detail="Removes documents, memory, chats and your photo. Your original files stay."
          >
            <button
              type="button"
              onClick={askErase}
              className="rounded-lg border border-error/30 px-4 py-2 text-sm text-error hover:bg-error-container/20"
            >
              Delete…
            </button>
          </DataRow>
        </div>
      </div>

      <div className="rounded-2xl border border-outline-variant/20 bg-surface-container/60 px-10 shadow-2xl">
        <ReportIssue
          onCopied={(message) => onToast(message)}
            onEmailFailed={() =>
              onToast(
                `Couldn't open Mail. Copy the report and send it to ${SUPPORT_EMAIL} yourself.`,
                "bad",
              )
            }
        />
      </div>

      <p className="text-center text-xs text-on-surface-variant">
        Answers can be wrong. Check anything important against the original file. ·{" "}
        <button
          type="button"
          onClick={openTerms}
          className="underline underline-offset-4 hover:text-on-surface"
        >
          Terms of Use
        </button>
      </p>
      <ConfirmDialog request={confirming} onClose={() => setConfirming(null)} />
    </div>
  );
}

function Row({
  icon,
  label,
  right,
}: {
  icon: string;
  label: string;
  right: ReactNode;
}) {
  return (
    <div className="flex items-center justify-between rounded-lg border border-transparent p-2 transition hover:border-outline-variant/10 hover:bg-surface-container-high">
      <div className="flex items-center gap-4">
        <Icon name={icon} className="text-sm text-on-surface-variant" />
        <span className="text-sm text-on-surface">{label}</span>
      </div>
      {right}
    </div>
  );
}

const ROW_BUTTON =
  "min-w-[88px] rounded-lg border border-outline-variant/20 bg-surface-variant px-4 py-2 text-sm text-on-surface hover:bg-surface-container-high disabled:opacity-50";

function DataRow({
  title,
  detail,
  children,
}: {
  title: string;
  detail: string;
  children: ReactNode;
}) {
  return (
    <div className="flex items-center justify-between gap-6 py-3">
      <div>
        <div className="text-sm text-on-surface">{title}</div>
        <div className="mt-0.5 text-xs text-on-surface-variant">{detail}</div>
      </div>
      <div className="flex-shrink-0">{children}</div>
    </div>
  );
}

function Divider() {
  return <div className="h-px w-full bg-outline-variant/10" />;
}

function Pill({ ok, children }: { ok: boolean; children: ReactNode }) {
  return (
    <div
      className={`flex items-center gap-2 rounded-full px-3 py-1 ${
        ok ? "bg-secondary-container/20" : "bg-error-container/30"
      }`}
    >
      <span className={`h-2 w-2 rounded-full ${ok ? "animate-pulse bg-secondary" : "bg-error"}`} />
      <span className={`font-mono text-[11px] uppercase ${ok ? "text-secondary" : "text-error"}`}>
        {children}
      </span>
    </div>
  );
}
