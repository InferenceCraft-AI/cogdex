import { useState } from "react";
import { moveToApplications } from "../api";
import { Icon } from "./Icon";

export function MoveToApplications() {
  const [moving, setMoving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function move() {
    setMoving(true);
    setError(null);
    try {
      await moveToApplications();
    } catch (e) {
      setError(typeof e === "string" ? e : "Couldn't move Cogdex. Drag it into Applications in Finder.");
      setMoving(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-surface p-6 text-on-surface">
      <div className="w-full max-w-md rounded-2xl border border-outline-variant/20 bg-surface-container p-8">
        <Icon name="drive_file_move" className="mb-4 text-3xl text-primary" />
        <h1 className="mb-2 text-xl font-semibold">Move Cogdex to Applications</h1>
        <p className="mb-6 text-sm text-on-surface-variant">
          Cogdex is running from the download. Move it so it keeps working after you eject the
          disk image, and so expiry reminders reach you.
        </p>
        <button
          type="button"
          disabled={moving}
          onClick={() => void move()}
          className="rounded-lg bg-primary px-5 py-2.5 text-sm font-medium text-on-primary disabled:opacity-60"
        >
          {moving ? "Moving…" : "Move to Applications"}
        </button>
        {error && <p className="mt-4 text-sm text-error">{error}</p>}
      </div>
    </div>
  );
}
