import { useCallback, useState } from "react";
import type { ViewId } from "../types";

type History = { past: ViewId[]; view: ViewId; ahead: ViewId[] };

/** The screen on show, with Back and Forward like Finder's. */
export function useViewHistory(initial: ViewId) {
  const [history, setHistory] = useState<History>({ past: [], view: initial, ahead: [] });

  const setView = useCallback((view: ViewId) => {
    setHistory((now) =>
      now.view === view ? now : { past: [...now.past, now.view].slice(-50), view, ahead: [] },
    );
  }, []);

  const back = useCallback(() => {
    setHistory((now) =>
      now.past.length
        ? { past: now.past.slice(0, -1), view: now.past[now.past.length - 1], ahead: [now.view, ...now.ahead] }
        : now,
    );
  }, []);

  const forward = useCallback(() => {
    setHistory((now) =>
      now.ahead.length
        ? { past: [...now.past, now.view], view: now.ahead[0], ahead: now.ahead.slice(1) }
        : now,
    );
  }, []);

  return { view: history.view, setView, back, forward };
}
