import { useEffect } from "react";

/**
 * Lets the window's macOS sidebar material show through while the sidebar is on
 * screen. Full-window screens without one keep their own background.
 */
export function useVibrancy() {
  useEffect(() => {
    if (!("__TAURI_INTERNALS__" in window) || !navigator.userAgent.includes("Mac")) return;
    document.documentElement.dataset.vibrancy = "";
    return () => {
      delete document.documentElement.dataset.vibrancy;
    };
  }, []);
}
