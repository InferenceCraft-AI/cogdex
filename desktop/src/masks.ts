/** Keeps the stars of a masked number: Markdown would show "***-**-2291" as "*--2291". */
export function keepMasks(text: string): string {
  return text.replace(/\*{2,}(?:[- ]\*{2,})+(?=[- ]\d)|\*{4,}(?=\d)/g, (stars) => stars.replace(/\*/g, "•"));
}
