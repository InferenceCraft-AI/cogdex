/**
 * Support contact and channel for this build.
 *
 * Beta keeps diagnostics easy to find and can open Mail after a copy.
 * Prod keeps Copy, but hides the email path until you decide otherwise.
 *
 * Set SUPPORT_EMAIL before inviting testers. Leave it empty and the Email
 * button stays hidden — nothing is invented here.
 */
export type Channel = "beta" | "prod";

export const CHANNEL: Channel = "beta";

/** Inbox for beta problem reports. Empty means no Email button. */
export const SUPPORT_EMAIL = "support@cogdex.app";

export function canEmailDiagnostics(): boolean {
  return CHANNEL === "beta" && SUPPORT_EMAIL.includes("@");
}

/** Diagnostics stay on the clipboard; mailto only carries a paste reminder. */
export function diagnosticsMailto(version: string): string {
  const subject = encodeURIComponent(`Cogdex ${version} diagnostics`);
  const body = encodeURIComponent(
    "Paste the Cogdex diagnostics report below (Edit → Paste).\n\n",
  );
  return `mailto:${SUPPORT_EMAIL}?subject=${subject}&body=${body}`;
}
