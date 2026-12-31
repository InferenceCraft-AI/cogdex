import { docGroup } from "./labels.ts";
import type { Library } from "./types.ts";

/** Questions this person's own documents can answer, so the first ask works. */
export function suggestions({ documents, alerts }: Pick<Library, "documents" | "alerts">): string[] {
  const found: string[] = [];
  for (const alert of alerts) {
    const named = /^(\p{Lu}\p{Ll}+) (?:\p{Lu}\p{Ll}+ )?(passport|visa)$/iu.exec(alert.name);
    if (!named || alert.days_left < 0) continue;
    found.push(`When does ${named[1]}’s ${named[2].toLowerCase()} expire?`);
    break;
  }
  if (alerts.length > 1) found.push("Which documents expire in the next 12 months?");
  const groups = new Set(documents.map((doc) => docGroup(doc.name).id));
  if (groups.has("insurance")) found.push("What is my insurance policy number?");
  if (documents.some((doc) => /tax.?return|1040/i.test(doc.name))) found.push("What was our tax refund?");
  return found.slice(0, 3);
}
