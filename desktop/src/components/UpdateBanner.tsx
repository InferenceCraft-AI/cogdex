import { relaunch } from "@tauri-apps/plugin-process";
import type { Update } from "@tauri-apps/plugin-updater";
import { useEffect, useState } from "react";
import { UPDATE_OFFER_EVENT } from "../appUpdate";
import { Icon } from "./Icon";

/**
 * Shows an update card only after the user taps Check for updates in Settings.
 * Nothing is downloaded until they click Update.
 */
export function UpdateBanner() {
  const [offer, setOffer] = useState<Update | null>(null);
  const [installing, setInstalling] = useState(false);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    function onOffer(event: Event) {
      const update = (event as CustomEvent<Update>).detail;
      if (!update) return;
      setFailed(false);
      setInstalling(false);
      setOffer(update);
    }
    window.addEventListener(UPDATE_OFFER_EVENT, onOffer);
    return () => window.removeEventListener(UPDATE_OFFER_EVENT, onOffer);
  }, []);

  if (!offer) return null;

  const notes = offer.body?.trim();

  return (
    <div className="fixed bottom-6 right-6 z-[150] w-full max-w-sm rounded-2xl border border-outline-variant/20 bg-surface-container-high px-5 py-4 shadow-2xl">
      <div className="flex gap-3">
        <Icon name="system_update_alt" className="mt-0.5 text-[22px] text-primary" />
        <div className="min-w-0 flex-1">
          <p className="text-sm font-medium text-on-surface">Cogdex {offer.version} is available</p>
          <p className="mt-1 whitespace-pre-wrap text-xs leading-relaxed text-on-surface-variant">
            {failed
              ? "Couldn't install the update. Check your connection and try again."
              : notes || "Your documents, saved details and questions stay as they are."}
          </p>
        </div>
      </div>
      <div className="mt-3 flex justify-end gap-2">
        <button
          type="button"
          disabled={installing}
          onClick={() => setOffer(null)}
          className="rounded-lg px-3 py-1.5 text-sm text-on-surface-variant hover:text-on-surface disabled:opacity-40"
        >
          Later
        </button>
        <button
          type="button"
          disabled={installing}
          onClick={() => {
            setInstalling(true);
            setFailed(false);
            void offer
              .downloadAndInstall()
              .then(() => relaunch())
              .catch(() => {
                setInstalling(false);
                setFailed(true);
              });
          }}
          className="rounded-lg bg-primary px-3 py-1.5 text-sm font-medium text-on-primary hover:opacity-90 disabled:opacity-50"
        >
          {installing ? "Installing…" : "Update"}
        </button>
      </div>
    </div>
  );
}
