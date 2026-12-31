import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import { keepMasks } from "../masks";

// Raw HTML in answers is not rendered (react-markdown's default): answers quote
// document text, and a document must not be able to inject markup into the app.
const components: Components = {
  p: ({ children }) => <p className="leading-relaxed">{children}</p>,
  strong: ({ children }) => <strong className="font-semibold">{children}</strong>,
  ul: ({ children }) => <ul className="ml-5 list-disc space-y-1">{children}</ul>,
  ol: ({ children }) => <ol className="ml-5 list-decimal space-y-1">{children}</ol>,
  code: ({ children }) => (
    <code className="rounded bg-surface-container-highest px-1 py-0.5 font-mono text-[0.9em]">
      {children}
    </code>
  ),
  a: ({ children }) => <span className="underline">{children}</span>,
  table: ({ children }) => (
    <div className="overflow-x-auto rounded-lg border border-outline-variant">
      <table className="w-full border-collapse text-left text-sm">{children}</table>
    </div>
  ),
  thead: ({ children }) => <thead className="bg-surface-container-high">{children}</thead>,
  th: ({ children }) => (
    <th className="whitespace-nowrap px-3 py-2 text-[12px] font-medium text-on-surface-variant">
      {children}
    </th>
  ),
  tr: ({ children }) => (
    <tr className="border-t border-outline-variant/60 first:border-t-0">{children}</tr>
  ),
  td: ({ children }) => (
    <td className="whitespace-nowrap px-3 py-2 text-sm text-on-surface">
      {children}
    </td>
  ),
};

export function Markdown({ text }: { text: string }) {
  return (
    <div className="flex flex-col gap-3 text-base text-on-surface">
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={components}>
        {keepMasks(text)}
      </ReactMarkdown>
    </div>
  );
}
