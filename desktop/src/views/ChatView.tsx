import { useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError, ask } from "../api";
import { Icon } from "../components/Icon";
import { Markdown } from "../components/Markdown";
import { sourceQuotes } from "../sourceQuote";
import type { AskResponse, ChatTurn, SavedMessage } from "../types";

// Matches MEMORY_CITATION in src/cogdex/agent.py.
const MEMORY_CITATION = "Saved memory";

type Message =
  | { kind: "user"; text: string }
  | { kind: "agent"; pending?: boolean; result?: AskResponse; error?: string };

function fromSaved(saved: SavedMessage): Message {
  return saved.role === "user"
    ? { kind: "user", text: saved.content }
    : {
        kind: "agent",
        result: { answer: saved.content, citations: saved.citations, sources: saved.sources },
      };
}

/** Turns already on screen — follow-ups like "yes" after "Did you mean Maya?" need these. */
function historyFromMessages(messages: Message[]): ChatTurn[] {
  const turns: ChatTurn[] = [];
  for (const message of messages) {
    if (message.kind === "user") {
      turns.push({ role: "user", content: message.text });
    } else if (message.result?.answer) {
      turns.push({ role: "assistant", content: message.result.answer });
    }
  }
  return turns;
}

type Props = {
  saved: SavedMessage[];
  onExchange: (question: string, result: AskResponse) => void;
  engineLabel: string;
  engineOk: boolean;
  onAuthError: () => void;
  onToast: (message: string, kind?: "ok" | "bad") => void;
};

export function ChatView({
  saved,
  onExchange,
  engineLabel,
  engineOk,
  onAuthError,
  onToast,
}: Props) {
  const [messages, setMessages] = useState<Message[]>(() => saved.map(fromSaved));
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [openSnippet, setOpenSnippet] = useState<string | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, openSnippet]);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    const text = question.trim();
    if (!text || busy) return;

    setQuestion("");
    setBusy(true);
    setOpenSnippet(null);
    const history = historyFromMessages(messages);
    setMessages((prev) => [...prev, { kind: "user", text }, { kind: "agent", pending: true }]);

    try {
      const result = await ask(text, history);
      onExchange(text, result);
      setMessages((prev) => {
        const next = [...prev];
        next[next.length - 1] = { kind: "agent", result };
        return next;
      });
    } catch (error) {
      const message = error instanceof Error ? error.message : "Request failed";
      if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
        onAuthError();
      }
      setMessages((prev) => {
        const next = [...prev];
        next[next.length - 1] = { kind: "agent", error: message };
        return next;
      });
      onToast(message, "bad");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="relative flex h-[calc(100vh-4rem)] flex-col overflow-hidden">
      <div className="flex flex-1 flex-col items-center overflow-y-auto px-6 pb-36 pt-10">
        <div className="flex w-full max-w-content flex-col gap-10">
          <div className="flex justify-center">
            <div className="flex items-center gap-2 rounded-full border border-outline-variant/10 bg-surface-container/50 px-4 py-2">
              <span
                className={`h-2 w-2 rounded-full ${engineOk ? "animate-pulse bg-primary" : "bg-error"}`}
              />
              <span className="font-mono text-[11px] uppercase tracking-widest text-on-surface-variant">
                {engineOk ? "Running on this Mac" : engineLabel}
              </span>
            </div>
          </div>

          <div className="flex flex-col gap-6">
            {messages.map((msg, index) =>
              msg.kind === "user" ? (
                <div key={index} className="flex justify-end">
                  <div className="max-w-[80%] rounded-2xl rounded-tr-sm border border-outline-variant/10 bg-surface-container-high px-6 py-4 shadow-sm">
                    <p className="text-base leading-relaxed text-on-surface">{msg.text}</p>
                  </div>
                </div>
              ) : (
                <div key={index} className="flex justify-start">
                  <div className="flex max-w-[90%] gap-4">
                    <div className="mt-2 flex h-8 w-8 flex-shrink-0 items-center justify-center rounded-full border border-outline-variant/20 bg-surface-container-highest">
                      <Icon name="psychology" className="text-lg text-primary" />
                    </div>
                    <div className="flex flex-col gap-2 border-l-2 border-primary/50 py-1 pl-3">
                      {msg.pending && (
                        <p className="text-sm text-on-surface-variant">Thinking…</p>
                      )}
                      {msg.error && <p className="text-base text-error">{msg.error}</p>}
                      {msg.result && (
                        <>
                          <Markdown text={msg.result.answer} />
                          {sourceQuotes(
                            msg.result.answer,
                            msg.result.citations ?? [],
                            msg.result.sources ?? [],
                          ).map((quote) => (
                            <figure
                              key={`${quote.file}:${quote.line}`}
                              className="rounded-lg border border-outline-variant/20 bg-surface-container-lowest px-3 py-2"
                            >
                              <blockquote className="font-mono text-[12.5px] text-on-surface">
                                {quote.line}
                              </blockquote>
                              <figcaption className="mt-1 text-[11px] text-on-surface-variant">
                                As printed in {quote.file}. Check it against the original before
                                using it.
                              </figcaption>
                            </figure>
                          ))}
                          {!!msg.result.citations?.length && (
                            <div className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1">
                              {msg.result.citations.map((name) =>
                                name === MEMORY_CITATION ? (
                                  <span
                                    key={name}
                                    title="From an entry in Memory & Index"
                                    className="flex items-center gap-1.5 text-[12.5px] text-memory"
                                  >
                                    <Icon name="auto_awesome" className="text-[14px]" />
                                    Something you told me
                                  </span>
                                ) : (
                                  <button
                                    key={name}
                                    type="button"
                                    onClick={() =>
                                      setOpenSnippet((cur) => (cur === name ? null : name))
                                    }
                                    className="flex items-center gap-1.5 text-[12.5px] text-secondary transition hover:underline"
                                  >
                                    <Icon name="description" className="text-[14px]" />
                                    {name}
                                  </button>
                                ),
                              )}
                            </div>
                          )}
                          {openSnippet && msg.result.sources && (
                            <pre className="mt-2 max-h-48 overflow-auto whitespace-pre-wrap rounded-lg border border-outline-variant/20 bg-surface-container-lowest p-3 font-mono text-[12px] text-on-surface-variant">
                              {msg.result.sources
                                .filter((s) => (s.source_path || "").endsWith(openSnippet))
                                .map((s) => s.content)
                                .join("\n\n---\n\n") || "No retrieved text for this file."}
                            </pre>
                          )}
                        </>
                      )}
                    </div>
                  </div>
                </div>
              ),
            )}
            <div ref={bottomRef} />
          </div>
        </div>
      </div>

      <div className="pointer-events-none absolute bottom-0 left-0 right-0 z-10 flex justify-center bg-gradient-to-t from-background via-background/90 to-transparent px-6 pb-6 pt-10">
        <form onSubmit={onSubmit} className="pointer-events-auto w-full max-w-content">
          <div className="relative flex items-end gap-2 rounded-2xl border border-outline-variant/20 bg-surface-container-low p-2 shadow-xl backdrop-blur-xl">
            <div className="relative flex min-h-11 flex-1 items-center">
              <span className="pointer-events-none absolute left-0 top-[11px] select-none font-mono text-[13px] text-primary">
                &gt;
              </span>
              <textarea
                rows={1}
                value={question}
                disabled={busy}
                onChange={(e) => setQuestion(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    void onSubmit(e);
                  }
                }}
                placeholder="Ask Cogdex anything about your files…"
                className="block max-h-[200px] min-h-11 w-full resize-none border-none bg-transparent py-[10px] pl-4 text-base text-on-surface outline-none placeholder:text-on-surface-variant/50"
              />
            </div>
            <button
              type="submit"
              disabled={busy || !question.trim()}
              className="mb-1 flex h-10 w-10 flex-shrink-0 items-center justify-center rounded-xl bg-primary text-on-primary transition hover:bg-primary-container disabled:opacity-40"
            >
              <Icon name="arrow_upward" filled />
            </button>
          </div>
          <div className="mt-2 text-center font-mono text-[10px] uppercase tracking-widest text-on-surface-variant/50">
            Enter to send · Shift + Enter for new line
          </div>
        </form>
      </div>
    </div>
  );
}
