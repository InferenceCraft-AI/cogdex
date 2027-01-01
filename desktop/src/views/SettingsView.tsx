import { open, save } from "@tauri-apps/plugin-dialog";
import { useEffect, useState, type ReactNode } from "react";
import {
  clearFacts,
  clearIndex,
  erasePersonalData,
  exportMemory,
  reindex,
  setSyncFolder,
  uninstallCogdex,
} from "../api";
import { checkForAppUpdate } from "../appUpdate";
import { ConfirmDialog, type ConfirmRequest } from "../components/ConfirmDialog";
import { Icon } from "../components/Icon";
import { MacRequirementsNotice } from "../components/MacRequirementsNotice";
import { ReportIssue } from "../components/ReportIssue";
import { openTerms } from "../components/TermsGate";
import { openOnMac } from "../files";
import { isInside, parentFolder, plural, shortenHome } from "../labels";
import { SUPPORT_EMAIL } from "../support";
import { savedTheme, setTheme, type ThemeChoice } from "../theme";
import type { SetupStatus } from "../types";
import { CARD, PAGE, PRIMARY, SECONDARY } from "../ui";

type Props = {
  status: SetupStatus | null;
  ready: boolean;
  onChanged: () => Promise<void>;
  onToast: (message: string, kind?: "ok" | "bad") => void;
  onOpenWizard: () => void;
};

export function SettingsView({ status, ready, onChanged, onToast, onOpenWizard }: Props) {
  const [busy, setBusy] = useState<string | null>(null);
  const [confirming, setConfirming] = useState<ConfirmRequest | null>(null);

  useEffect(() => {
    void onChanged().catch(() => undefined);
    // Only on opening; the app keeps itself up to date after that.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function run(name: string, work: () => Promise<string | null>) {
    setBusy(name);
    try {
      const done = await work();
      await onChanged();
      if (done) onToast(done);
    } catch (error) {
      onToast(error instanceof Error ? error.message : "That didn’t work. Try again.", "bad");
      // Part of it may have worked, so show what is there now.
      await onChanged().catch(() => undefined);
    } finally {
      setBusy(null);
    }
  }

  async function saveFolder(folder: string) {
    const saved = await setSyncFolder(folder);
    return `Your Cogdex folder is now ${shortenHome(saved.sync_dir)}`;
  }

  const changeFolder = () =>
    run("folder", async () => {
      const folder = await open({
        directory: true,
        multiple: false,
        // Opened inside the folder, it shows only greyed-out files and no folder to pick.
        defaultPath: status ? parentFolder(status.sync_dir) : undefined,
        title: "Choose your Cogdex folder",
      });
      if (!folder) return null;
      if (folder === status?.sync_dir) {
        return "That’s already your Cogdex folder. Choose a different one to change it.";
      }
      // The picker opens one level up, so pressing Open too soon picks all of Documents.
      if (status && isInside(status.sync_dir, folder)) {
        setConfirming({
          title: `Use everything in ${shortenHome(folder)}?`,
          message:
            "Your Cogdex folder is inside this one. Cogdex will read every document here, including in all the folders inside it. To use just one of those folders, cancel and select it before pressing Open.",
          confirmLabel: "Use this folder",
          onConfirm: () => void run("folder", () => saveFolder(folder)),
        });
        return null;
      }
      return saveFolder(folder);
    });

  const exportSaved = () =>
    run("export", async () => {
      const path = await save({
        defaultPath: "Cogdex saved details.csv",
        filters: [{ name: "Spreadsheet (CSV)", extensions: ["csv"] }],
      });
      if (!path) return null;
      const saved = await exportMemory(path);
      return `Saved ${plural(saved.facts, "detail")} to ${shortenHome(saved.path)}`;
    });

  const checkUpdates = () =>
    run("update", async () => {
      const result = await checkForAppUpdate();
      if (result === "dev") return "Update checks are off in the development build";
      if (result === "current") return "You have the latest version";
      if (result === "available") return null;
      throw new Error("Couldn’t check for updates. Check your internet connection and try again.");
    });

  return (
    <div className={PAGE}>
      <h1 className="text-[22px] font-semibold tracking-tight">Settings</h1>

      <MacRequirementsNotice setupComplete={ready} />

      <Section title="General">
        <Row
          title={ready ? "Cogdex is ready" : "Setup isn’t finished"}
          detail={
            ready
              ? "It works without the internet. Your documents and questions stay on this Mac."
              : status?.user_message || "Cogdex needs one download before it can answer questions."
          }
        >
          {ready ? (
            <Icon name="check_circle" filled className="text-[24px] text-primary" />
          ) : (
            <button type="button" onClick={onOpenWizard} className={PRIMARY}>
              Finish setup
            </button>
          )}
        </Row>
        <Row
          title="Your Cogdex folder"
          detail={
            <>
              <button
                type="button"
                onClick={() => status && openOnMac(status.sync_dir)}
                className="break-all text-left font-medium text-primary hover:underline"
              >
                {status ? shortenHome(status.sync_dir) : "—"}
              </button>
              <br />
              Documents you put here are added. If you delete one, Cogdex forgets it and the details
              saved from it.
            </>
          }
        >
          <button
            type="button"
            disabled={!!busy || !status}
            onClick={() => void changeFolder()}
            className={SECONDARY}
          >
            Change…
          </button>
        </Row>
        <Row title="Appearance" detail="How Cogdex looks on this Mac.">
          <AppearancePicker />
        </Row>
        <Row title="Updates" detail="Cogdex only checks when you ask it to.">
          <button type="button" disabled={!!busy} onClick={() => void checkUpdates()} className={SECONDARY}>
            {busy === "update" ? "Checking…" : "Check now"}
          </button>
        </Row>
      </Section>

      <Section
        title="Your information"
        note="Kept only on this Mac, without its own encryption. Your Mac’s password and FileVault protect it."
      >
        <Row title="Save a copy of your saved details" detail="Creates a spreadsheet file.">
          <button type="button" disabled={!!busy} onClick={() => void exportSaved()} className={SECONDARY}>
            Save a copy…
          </button>
        </Row>
        <Row
          title="Read all documents again"
          detail="Try this if answers seem out of date."
        >
          <button
            type="button"
            disabled={!!busy}
            onClick={() =>
              setConfirming({
                title: "Read all documents again?",
                message:
                  "This can take a few minutes. Your documents and saved details are kept.",
                confirmLabel: "Read again",
                onConfirm: () =>
                  void run("reindex", async () => {
                    await reindex();
                    return "All documents have been read again";
                  }),
              })
            }
            className={SECONDARY}
          >
            {busy === "reindex" ? "Reading…" : "Read again"}
          </button>
        </Row>
        <Row title="Forget all documents" detail="Your original files are not touched.">
          <DangerButton
            disabled={!!busy}
            onClick={() =>
              setConfirming({
                title: "Forget all documents?",
                message:
                  "Cogdex won’t be able to answer from them until you add them again. Your original files and saved details are kept.",
                confirmLabel: "Forget documents",
                typeToConfirm: "forget",
                onConfirm: () =>
                  void run("clear", async () => {
                    await clearIndex();
                    return "Documents forgotten";
                  }),
              })
            }
          />
        </Row>
        <Row title="Forget all saved details" detail="Includes details you typed in yourself.">
          <DangerButton
            disabled={!!busy}
            onClick={() =>
              setConfirming({
                title: "Forget all saved details?",
                message: "Every saved detail will be deleted. This can’t be undone.",
                confirmLabel: "Forget details",
                typeToConfirm: "forget",
                onConfirm: () =>
                  void run("facts", async () => {
                    await clearFacts();
                    return "Saved details forgotten";
                  }),
              })
            }
          />
        </Row>
        <Row
          title="Delete everything in Cogdex"
          detail="Documents, saved details, questions and your photo. Your original files are not touched."
        >
          <DangerButton
            label="Delete…"
            disabled={!!busy}
            onClick={() =>
              setConfirming({
                title: "Delete everything in Cogdex?",
                message:
                  "Documents, saved details, questions and your photo will be removed from Cogdex. The files in your Cogdex folder stay, and Cogdex stops reading them until you ask. This can’t be undone.",
                confirmLabel: "Delete everything",
                typeToConfirm: "delete",
                onConfirm: () =>
                  void run("erase", async () => {
                    try {
                      await erasePersonalData();
                    } finally {
                      window.dispatchEvent(new Event("cogdex-data-erased"));
                    }
                    return "Everything in Cogdex was deleted";
                  }),
              })
            }
          />
        </Row>
      </Section>

      <Section title="Help">
        <ReportIssue
          className="px-5"
          onCopied={(message) => onToast(message)}
          onEmailFailed={() =>
            onToast(`Couldn’t open Mail. Send the copied report to ${SUPPORT_EMAIL} yourself.`, "bad")
          }
        />
      </Section>

      <Section title="Uninstall">
        <Row
          title="Uninstall Cogdex"
          detail="Removes the app, its AI and everything it saved. Your original files are not touched."
        >
          <DangerButton
            label={busy === "uninstall" ? "Uninstalling…" : "Uninstall…"}
            disabled={!!busy}
            onClick={() =>
              setConfirming({
                title: "Uninstall Cogdex?",
                message: (
                  <>
                    <p>
                      This removes Cogdex from this Mac, with its AI (about 3 GB), your saved details,
                      questions and reminders. This can’t be undone, so save a copy of your details first
                      if you want them.
                    </p>
                    <p className="mt-2">
                      The files in your Cogdex folder stay. So does Ollama, if you installed it yourself.
                    </p>
                  </>
                ),
                confirmLabel: "Uninstall",
                typeToConfirm: "uninstall",
                onConfirm: () =>
                  void run("uninstall", async () => {
                    await uninstallCogdex();
                    return null;
                  }),
              })
            }
          />
        </Row>
      </Section>

      <p className="text-center text-xs text-on-surface-variant">
        Answers can be wrong. Check anything important against the original. ·{" "}
        <button type="button" onClick={openTerms} className="underline hover:text-on-surface">
          Terms of Use
        </button>
      </p>
      <ConfirmDialog request={confirming} onClose={() => setConfirming(null)} />
    </div>
  );
}

const APPEARANCES: [ThemeChoice, string][] = [
  ["system", "Match my Mac"],
  ["light", "Light"],
  ["dark", "Dark"],
];

function AppearancePicker() {
  const [choice, setChoice] = useState(savedTheme);
  return (
    <div
      role="radiogroup"
      aria-label="Appearance"
      className="flex gap-1 rounded-lg bg-surface-container-high p-1"
    >
      {APPEARANCES.map(([value, label]) => (
        <label
          key={value}
          className="cursor-pointer rounded-lg px-3 py-1.5 text-sm font-medium text-on-surface-variant transition hover:text-on-surface has-checked:bg-primary-soft has-checked:text-primary has-focus-visible:outline-2 has-focus-visible:outline-primary"
        >
          <input
            type="radio"
            name="appearance"
            className="sr-only"
            checked={choice === value}
            onChange={() => {
              setChoice(value);
              setTheme(value);
            }}
          />
          {label}
        </label>
      ))}
    </div>
  );
}

function Section({ title, note, children }: { title: string; note?: string; children: ReactNode }) {
  return (
    <section>
      <h2 className="mb-2 text-[15px] font-semibold">{title}</h2>
      <div className={`${CARD} divide-y divide-outline-variant/50`}>{children}</div>
      {note && <p className="mt-2 px-1 text-xs text-on-surface-variant">{note}</p>}
    </section>
  );
}

function Row({ title, detail, children }: { title: string; detail: ReactNode; children: ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-6 px-5 py-4">
      <div className="min-w-0">
        <div className="text-sm font-medium">{title}</div>
        <div className="mt-0.5 text-[13px] leading-relaxed text-on-surface-variant">{detail}</div>
      </div>
      <div className="shrink-0">{children}</div>
    </div>
  );
}

function DangerButton({
  label = "Forget…",
  disabled,
  onClick,
}: {
  label?: string;
  disabled: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      disabled={disabled}
      onClick={onClick}
      className="rounded-lg border border-outline-variant px-4 py-2 text-sm font-medium text-error transition hover:bg-error-container disabled:opacity-50"
    >
      {label}
    </button>
  );
}
