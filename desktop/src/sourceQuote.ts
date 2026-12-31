export type Quote = { file: string; line: string };

type Source = { source_path?: string | null; content: string };

// Same shape as _IDENTIFIER in src/cogdex/agent.py: passport, policy and member numbers.
const IDENTIFIER = /[A-Z0-9][A-Z0-9-]{4,}/g;
// "1234 0000 1111": an account number printed in groups, each too short on its own.
const GROUPED = /(?<![A-Z0-9-])\d{2,}(?: \d{2,})+(?![A-Z0-9-])/g;
// The summary mrz.py puts above a passport page is derived text, not the scan.
const DERIVED = /^PASSPORT DETAILS \(decoded[^\n]*\n(?:[^\n]+\n?)*/;
const MAX_LINE = 160;

function identifiers(text: string): string[] {
  const found = text.toUpperCase().match(IDENTIFIER) ?? [];
  const grouped = (text.match(GROUPED) ?? []).filter((run) => run.replace(/ /g, "").length >= 8);
  const single = found.filter((token) => /\d/.test(token) && !/^\d{4}-\d{2}-\d{2}$/.test(token));
  return [...new Set([...grouped, ...single])];
}

function fileName(path: string | null | undefined): string {
  return (path ?? "").split("/").pop() || "unknown source";
}

function holds(line: string, id: string): boolean {
  const upper = line.toUpperCase();
  return upper.includes(id) || upper.replace(/\s+/g, "").includes(id.replace(/ /g, ""));
}

function trim(line: string, id: string): string {
  const clean = line.trim().replace(/\s+/g, " ");
  if (clean.length <= MAX_LINE) return clean;
  const at = Math.max(0, clean.toUpperCase().indexOf(id) - MAX_LINE / 2);
  return `${at ? "…" : ""}${clean.slice(at, at + MAX_LINE).trim()}…`;
}

/**
 * The line of each cited document that prints an identifier from the answer, so a
 * passport or policy number can be checked against the page without opening it.
 * Lines from the scan are preferred over machine-readable lines and derived summaries.
 */
export function sourceQuotes(answer: string, citations: string[], sources: Source[]): Quote[] {
  const wanted = identifiers(answer);
  if (!wanted.length) return [];
  const cited = new Set(citations);
  const quotes: Quote[] = [];
  const seen = new Set<string>();

  for (const id of wanted) {
    for (const source of sources) {
      const file = fileName(source.source_path);
      if (!cited.has(file)) continue;
      const derived = source.content.match(DERIVED)?.[0] ?? "";
      const scan = source.content.slice(derived.length).split("\n");
      const ranked = [
        ...scan.filter((line) => !line.includes("<<")),
        ...scan.filter((line) => line.includes("<<")),
        ...derived.split("\n"),
      ];
      const line = ranked.find((candidate) => holds(candidate, id));
      if (!line) continue;
      const key = `${file}\n${line}`;
      if (!seen.has(key)) {
        seen.add(key);
        quotes.push({ file, line: trim(line, id) });
      }
      break;
    }
  }
  return quotes.slice(0, 3);
}
