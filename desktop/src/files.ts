import { open } from "@tauri-apps/plugin-dialog";
import { openPath, revealItemInDir } from "@tauri-apps/plugin-opener";

// Matches SUPPORTED_SUFFIXES in src/cogdex/memory/semantic.py.
const READABLE = [
  "pdf", "png", "jpg", "jpeg", "webp", "tif", "tiff", "heic", "heif",
  "doc", "docx", "rtf", "odt", "txt", "md", "markdown",
  "xlsx", "csv", "tsv", "pptx", "eml", "html", "htm",
];

export async function chooseDocuments(kind: "files" | "folder"): Promise<string[]> {
  if (kind === "folder") {
    const folder = await open({ multiple: false, directory: true, title: "Choose a folder to add" });
    return folder ? [folder] : [];
  }
  const files = await open({
    multiple: true,
    directory: false,
    title: "Choose documents to add",
    filters: [{ name: "Documents and photos", extensions: READABLE }],
  });
  return files ?? [];
}

/** Open a file or folder; show it in Finder when it cannot be opened directly. */
export function openOnMac(path: string) {
  openPath(path).catch(() => revealItemInDir(path).catch(() => undefined));
}
