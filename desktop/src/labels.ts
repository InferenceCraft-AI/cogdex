/** Turn file names into words a person would use: "106_Drivers_Licence_Leo.pdf" → "Drivers Licence Leo". */

export type DocGroup = { id: string; label: string; icon: string };

const GROUPS: (DocGroup & { match: RegExp })[] = [
  { id: "identity", label: "Passports, visas and ID", icon: "badge", match: /passport|visa|licen[cs]e|\bi ?797|\bi ?94|birth|marriage|identity|\bid\b|social security|green card/i },
  { id: "insurance", label: "Insurance", icon: "shield", match: /insur|policy|aetna|cigna|geico/i },
  { id: "money", label: "Tax, pay and banking", icon: "account_balance", match: /tax|\bw ?2\b|1099|1040|pay ?stub|payslip|bank|checking|savings|statement of account|credit card|receipt|invoice/i },
  { id: "health", label: "Health", icon: "favorite", match: /medical|health|vaccin|clinic|doctor|prescription|lab|dental|hospital/i },
  { id: "home", label: "Home and bills", icon: "home", match: /lease|deed|mortgage|rent|utilit|electric|energy|water|gas|internet|bill|property|\bhoa\b/i },
  { id: "vehicle", label: "Car", icon: "directions_car", match: /vehicle|(?<!\b(?:camp|voter|school|event|class|course|business|company|student|marriage|birth|conference) )registration|\bcar\b|\bauto\b|parking/i },
  { id: "school", label: "School and work", icon: "school", match: /school|report card|transcript|diploma|degree|resume|offer letter|employment/i },
];

const OTHER: DocGroup = { id: "other", label: "Other documents", icon: "description" };

export const DOC_GROUPS: DocGroup[] = [...GROUPS.map(({ id, label, icon }) => ({ id, label, icon })), OTHER];

export function docTitle(name: string): string {
  const words = name
    .replace(/\.[a-z0-9]{1,8}$/i, "")
    .replace(/[_-]+/g, " ")
    .replace(/([a-z])([A-Z])/g, "$1 $2")
    // A scan or list number says nothing. A year does.
    .replace(/^(?!(?:19|20)\d\d\b)\d{1,4}\s+(?=[A-Za-z]{2})/, "")
    // "110 H4 Visa": three digits at most, so "1099 K1" keeps its form number.
    .replace(/^\d{1,3}\s+(?=[A-Za-z]\d)/, "")
    .replace(/\s+/g, " ")
    .trim();
  return words || name;
}

/** Documents whose name has every word. The group's name counts only when no document's own name does:
 * "visa" listed every passport and licence, because they sit under "Passports, visas and ID". */
export function findDocuments<T extends { name: string }>(documents: T[], typed: string): T[] {
  const words = typed.toLowerCase().split(/\s+/).filter(Boolean);
  const having = (text: (doc: T) => string) =>
    documents.filter((doc) => words.every((word) => text(doc).toLowerCase().includes(word)));
  const named = having((doc) => `${docTitle(doc.name)} ${doc.name}`);
  return named.length ? named : having((doc) => `${docTitle(doc.name)} ${doc.name} ${docGroup(doc.name).label}`);
}

export function docGroup(name: string): DocGroup {
  const title = docTitle(name);
  return GROUPS.find((group) => group.match.test(title)) ?? OTHER;
}

/** "policy number" → "Policy number". An approval notice runs from a start date to an end date. */
export function sentence(text: string, kind = ""): string {
  const words = `${/^approval/i.test(kind) ? "approval notice " : ""}${text}`
    .replace(/^approval notice date of expiry$/i, kind ? "end date" : "approval notice end date")
    .replace(/^approval notice (?=.)/i, (start) => (kind ? "" : start))
    .replace(/_/g, " ").replace(/\bid\b/g, "ID").trim();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

/** "2027-03-14" → "14 Mar 2027" in the Mac's own date style; anything else is unchanged. */
export function niceDate(value: string): string {
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(value);
  if (!match) return value;
  return new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3])).toLocaleDateString(
    undefined,
    { day: "numeric", month: "short", year: "numeric" },
  );
}

/** The day a document was added, here. It is stored in UTC: "2026-12-29 02:09:36". */
export function addedDate(value: string): string {
  const match = /^(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2}:\d{2})/.exec(value);
  if (!match) return niceDate(value);
  const added = new Date(`${match[1]}T${match[2]}Z`);
  const two = (n: number) => String(n).padStart(2, "0");
  return niceDate(`${added.getFullYear()}-${two(added.getMonth() + 1)}-${two(added.getDate())}`);
}

export function initials(name: string): string {
  const parts = name.split(/[\s_]+/).filter((part) => /^\p{L}/u.test(part));
  return ((parts[0]?.[0] ?? "") + (parts.length > 1 ? parts[parts.length - 1][0] : "")).toUpperCase();
}

export function plural(count: number, one: string, many = `${one}s`): string {
  return `${count.toLocaleString()} ${count === 1 ? one : many}`;
}

export function shortenHome(path: string): string {
  return path.replace(/^\/Users\/[^/]+/, "~");
}

/** A folder's own name, as Finder shows it. */
export function folderName(path: string): string {
  return path.replace(/\/+$/, "").split("/").pop() || path;
}

/** The folder a file or folder sits in. */
export function parentFolder(path: string): string {
  return path.replace(/\/+$/, "").replace(/\/[^/]*$/, "") || "/";
}

/** Whether `inner` is somewhere inside `outer`. */
export function isInside(inner: string, outer: string): boolean {
  return inner.startsWith(`${outer.replace(/\/+$/, "")}/`) && inner !== outer;
}

/** Same steps as _time_left in expiry.py, so an answer and this screen agree. */
export function timeLeft(days: number): string {
  if (days === 0) return "Expires today";
  const abs = Math.abs(days);
  const months = Math.round(abs / 30.44);
  const span =
    abs < 45
      ? `${abs} day${abs === 1 ? "" : "s"}`
      : months < 24
        ? `${months} months`
        : `${Math.floor(months / 12)} years`;
  return days < 0 ? `Expired ${span} ago` : `In ${span}`;
}
