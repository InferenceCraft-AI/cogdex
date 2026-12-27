import { check, type Update } from "@tauri-apps/plugin-updater";

/** Dispatched when Setup finds an update the user can install. */
export const UPDATE_OFFER_EVENT = "cogdex-update-offer";

export type UpdateCheckResult = "dev" | "current" | "available" | "error";

/**
 * Ask cogdex.app whether a newer build exists. Only call this when the user
 * taps Check for updates — Cogdex does not phone home on its own after setup.
 */
export async function checkForAppUpdate(): Promise<UpdateCheckResult> {
  if (import.meta.env.DEV) return "dev";
  try {
    const update = await check();
    if (!update) return "current";
    window.dispatchEvent(new CustomEvent<Update>(UPDATE_OFFER_EVENT, { detail: update }));
    return "available";
  } catch {
    return "error";
  }
}
