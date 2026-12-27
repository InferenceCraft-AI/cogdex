import {
  isPermissionGranted,
  requestPermission,
  sendNotification,
} from "@tauri-apps/plugin-notification";
import { claimDueNotices } from "./api";

async function ensurePermission(): Promise<boolean> {
  if (await isPermissionGranted()) return true;
  return (await requestPermission()) === "granted";
}

/**
 * A Mac banner for a change made while Cogdex was in the background. Never
 * prompts for permission here, since a prompt out of nowhere about a background
 * change would be confusing.
 */
export async function notifyIfInBackground(body: string): Promise<void> {
  if (!(await isPermissionGranted())) return;
  sendNotification({ title: "Cogdex", body });
}

/** Show due expiry banners as Cogdex notifications. Returns how many were shown. */
export async function deliverDueNotices(): Promise<number> {
  const allowed = await ensurePermission();
  if (!allowed) return 0;
  const notices = await claimDueNotices();
  for (const notice of notices) {
    sendNotification({ title: notice.title, body: notice.body });
  }
  return notices.length;
}