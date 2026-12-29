import { useEffect } from "react";

type Shortcuts = {
  onNewChat: () => void;
  onSettings: () => void;
  onSearch: () => void;
  onBack: () => void;
  onForward: () => void;
};

/** ⌘N new chat, ⌘, Settings, ⌘F find a document, ⌘[ back, ⌘] forward. */
export function useShortcuts(enabled: boolean, actions: Shortcuts) {
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (!(event.metaKey || event.ctrlKey) || event.altKey || event.shiftKey || event.repeat) return;
      const action = {
        n: actions.onNewChat,
        ",": actions.onSettings,
        f: actions.onSearch,
        "[": actions.onBack,
        "]": actions.onForward,
      }[event.key.toLowerCase()];
      if (!action) return;
      event.preventDefault();
      if (enabled) action();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });
}
