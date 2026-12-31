/** Light, dark, or whatever the Mac is set to. Kept on this Mac, not in the library. */
export type ThemeChoice = "system" | "light" | "dark";

const KEY = "cogdex.theme";

export function parseChoice(saved: string | null): ThemeChoice {
  return saved === "light" || saved === "dark" ? saved : "system";
}

export function resolveTheme(choice: ThemeChoice, macIsDark: boolean): "light" | "dark" {
  return choice === "system" ? (macIsDark ? "dark" : "light") : choice;
}

export function savedTheme(): ThemeChoice {
  return parseChoice(localStorage.getItem(KEY));
}

const macIsDark = () => window.matchMedia("(prefers-color-scheme: dark)");

function paint(choice: ThemeChoice) {
  document.documentElement.dataset.theme = resolveTheme(choice, macIsDark().matches);
}

async function paintTitleBar(choice: ThemeChoice) {
  try {
    const { getCurrentWindow } = await import("@tauri-apps/api/window");
    await getCurrentWindow().setTheme(choice === "system" ? null : choice);
  } catch {
    // In a browser there is no title bar to colour.
  }
}

export function setTheme(choice: ThemeChoice) {
  localStorage.setItem(KEY, choice);
  paint(choice);
  void paintTitleBar(choice);
}

/** Call once, before the first render, so the window never flashes the other colours. */
export function startTheme() {
  paint(savedTheme());
  void paintTitleBar(savedTheme());
  macIsDark().addEventListener("change", () => paint(savedTheme()));
}
