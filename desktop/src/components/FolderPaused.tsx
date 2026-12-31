import { useState } from "react";
import { setSyncFolder } from "../api";
import { shortenHome } from "../labels";
import { SECONDARY } from "../ui";

type Props = {
  syncDir: string;
  onResumed: () => Promise<unknown>;
  onToast: (message: string, kind?: "ok" | "bad") => void;
};

/** After deleting documents, the folder stays unread until someone asks for it. */
export function FolderPaused({ syncDir, onResumed, onToast }: Props) {
  const [busy, setBusy] = useState(false);

  async function resume() {
    setBusy(true);
    try {
      await setSyncFolder(syncDir);
      await onResumed();
    } catch (error) {
      onToast(error instanceof Error ? error.message : "Couldn’t read the folder. Try again.", "bad");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section
      role="status"
      className="flex flex-wrap items-center gap-4 rounded-[10px] bg-surface-container-high px-5 py-4 text-left text-sm"
    >
      <div className="min-w-[240px] flex-1">
        <h2 className="font-semibold">Cogdex isn’t reading your folder</h2>
        <p className="mt-1 text-on-surface-variant">
          You deleted your documents from Cogdex, so it leaves the files in {shortenHome(syncDir)}{" "}
          alone.
        </p>
      </div>
      <button type="button" disabled={busy} onClick={() => void resume()} className={SECONDARY}>
        Read my folder again
      </button>
    </section>
  );
}
