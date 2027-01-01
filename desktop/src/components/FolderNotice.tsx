import { open } from "@tauri-apps/plugin-dialog";
import { useState } from "react";
import { setSyncFolder } from "../api";
import { openOnMac } from "../files";
import { isInside, parentFolder, shortenHome } from "../labels";

const BUTTON =
  "rounded-lg border border-outline-variant/20 px-3 py-1.5 text-sm text-on-surface hover:bg-surface-container-high";

/** Says where the Cogdex folder is, so it does not turn up in Documents unexplained. */
export function FolderNotice({ syncDir, onChanged }: { syncDir: string; onChanged: () => void }) {
  const [problem, setProblem] = useState("");
  const madeByCogdex = syncDir.endsWith("/Documents/Cogdex_Sync");

  async function choose() {
    setProblem("");
    try {
      const folder = await open({
        directory: true,
        multiple: false,
        defaultPath: parentFolder(syncDir),
        title: "Choose your Cogdex folder",
      });
      if (!folder || folder === syncDir) return;
      // The picker opens one level up, so pressing Open too soon picks all of Documents.
      if (isInside(syncDir, folder)) {
        setProblem(
          "That would make Cogdex read everything in that folder. Select one folder inside it, or change this later in Settings.",
        );
        return;
      }
      await setSyncFolder(folder);
      onChanged();
    } catch (error) {
      setProblem(error instanceof Error ? error.message : "The folder could not be changed.");
    }
  }

  return (
    <section className="rounded-lg border border-outline-variant/15 bg-surface-container-low p-4">
      <h2 className="text-sm font-semibold text-on-surface">
        {madeByCogdex ? "Cogdex made you a folder" : "Your Cogdex folder"}
      </h2>
      <p className="mt-1 text-[13px] text-on-surface-variant">
        {madeByCogdex ? "Documents → Cogdex_Sync" : shortenHome(syncDir)}. Anything you put there,
        Cogdex reads so you can ask about it.
      </p>
      <div className="mt-3 flex flex-wrap gap-2">
        <button type="button" className={BUTTON} onClick={() => openOnMac(syncDir)}>
          Show in Finder
        </button>
        <button type="button" className={BUTTON} onClick={() => void choose()}>
          Choose a different folder
        </button>
      </div>
      {problem && (
        <p role="alert" className="mt-2 text-[13px] text-error">
          {problem}
        </p>
      )}
    </section>
  );
}
