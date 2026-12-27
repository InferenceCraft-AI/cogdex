import { useEffect, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import { Icon } from "./Icon";

type SystemInfo = {
  memoryTotalGb: number | null;
  diskFreeGb: number | null;
};

// Keep in sync with the requirements on the website.
const MIN_MEMORY_GB = 7.5;
const SETUP_DISK_GB = 5;

type Props = {
  /** Downloads are finished, so free disk space no longer blocks setup. */
  setupComplete: boolean;
  className?: string;
};

/** Renders nothing unless this Mac is short on memory or disk space. */
export function MacRequirementsNotice({ setupComplete, className = "" }: Props) {
  const [sys, setSys] = useState<SystemInfo | null>(null);

  useEffect(() => {
    invoke<SystemInfo>("system_info")
      .then(setSys)
      .catch(() => setSys(null));
  }, []);

  if (!sys) return null;

  const warnings: string[] = [];
  if (sys.memoryTotalGb != null && sys.memoryTotalGb < MIN_MEMORY_GB) {
    warnings.push(
      `This Mac has ${Math.round(sys.memoryTotalGb)} GB of memory. Cogdex needs at least 8 GB, so answers may be slow or fail.`,
    );
  }
  if (!setupComplete && sys.diskFreeGb != null && sys.diskFreeGb < SETUP_DISK_GB) {
    warnings.push(
      `Setup needs about ${SETUP_DISK_GB} GB of free space, and this Mac has ${sys.diskFreeGb.toFixed(1)} GB. Free up some space, then try again.`,
    );
  }
  if (warnings.length === 0) return null;

  return (
    <div
      className={`flex items-start gap-3 rounded-xl border border-amber-300/20 bg-amber-300/5 p-4 text-sm text-amber-100 ${className}`}
    >
      <Icon name="warning" className="mt-0.5 text-base text-amber-300" />
      <div className="flex flex-col gap-1">
        {warnings.map((warning) => (
          <p key={warning}>{warning}</p>
        ))}
      </div>
    </div>
  );
}
