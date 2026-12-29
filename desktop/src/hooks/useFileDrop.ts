import { getCurrentWebview } from "@tauri-apps/api/webview";
import { useEffect, useRef, useState } from "react";

/** Files or folders dragged onto the window. True while something is held over it. */
export function useFileDrop(enabled: boolean, onDrop: (paths: string[]) => void): boolean {
  const [over, setOver] = useState(false);
  const latest = useRef({ enabled, onDrop });
  latest.current = { enabled, onDrop };

  useEffect(() => {
    let stopped = false;
    let unlisten: (() => void) | undefined;
    // Outside the app (a plain browser) there is nothing to listen to.
    try {
      void getCurrentWebview()
        .onDragDropEvent(({ payload }) => {
          if (payload.type === "leave") setOver(false);
          else if (payload.type === "drop") {
            setOver(false);
            if (latest.current.enabled && payload.paths.length) latest.current.onDrop(payload.paths);
          } else if (payload.type === "enter") setOver(payload.paths.length > 0);
        })
        .then((stop) => {
          if (stopped) stop();
          else unlisten = stop;
        })
        .catch(() => {});
    } catch {
      /* no webview */
    }
    return () => {
      stopped = true;
      unlisten?.();
    };
  }, []);

  return over && enabled;
}
