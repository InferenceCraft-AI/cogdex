import { useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError, ask } from "../api";
import { BrandMark } from "../components/BrandMark";
import { DocumentPreview } from "../components/DocumentPreview";
import { Icon } from "../components/Icon";
import { Markdown } from "../components/Markdown";
import { docTitle } from "../labels";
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

/** Typed and suggested questions differ in apostrophes and capitals. */
function sameQuestion(a: string, b: string): boolean {
  const plain = (text: string) => text.trim().toLowerCase().replace(/’/g, "'");
  return plain(a) === plain(b);
}

type Props = {
  saved: SavedMessage[];
  /** A question typed on Home, handed over once. */
  takeQuestion: () => string | null;
  suggestions: string[];
  onExchange: (question: string, result: AskResponse) => void;
  onAuthError: () => void;
  onToast: (message: string, kind?: "ok" | "bad") => void;
};

export function ChatView({
  saved,
  takeQuestion,
  suggestions,
  onExchange,
  onAuthError,
  onToast,
}: Props) {
  const [messages, setMessages] = useState<Message[]>(() => saved.map(fromSaved));
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [preview, setPreview] = useState<{ path: string; passages: string } | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  useEffect(() => {
    if (!preview) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setPreview(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [preview]);

  /** Show the document behind an answer, or hide it if it is already showing. */
  function togglePreview(name: string, result: AskResponse) {
    const used = (result.sources ?? []).filter((s) => s.source_path?.split("/").pop() === name);
    const path = used[0]?.source_path;
    if (!path) {
      onToast("Cogdex no longer has this document", "bad");
      return;
    }
    const passages = used.map((s) => s.content).join("\n\n");
    setPreview((now) => (now?.path === path ? null : { path, passages }));
  }

  // An answer asked for before leaving this chat and coming back. While a
  // question is running here, send() shows its own.
  const shownSaved = useRef(saved);
  useEffect(() => {
    if (saved === shownSaved.current) return;
    shownSaved.current = saved;
    if (!busy) setMessages(saved.map(fromSaved));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [saved]);

  useEffect(() => {
    const handed = takeQuestion();
    if (handed) void send(handed);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    void send(question);
  }

  async function send(asked: string) {
    const text = asked.trim();
    if (!text || busy) return;

    setQuestion("");
    setBusy(true);
    setPreview(null);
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

  const last = messages[messages.length - 1];
  const followUps =
    !busy && last?.kind === "agent" && last.result
      ? suggestions.filter(
          (text) => !messages.some((m) => m.kind === "user" && sameQuestion(m.text, text)),
        )
      : [];

  return (
    <div className="relative flex h-[calc(100vh-3.25rem)] overflow-hidden">
      <div className="relative flex min-w-0 flex-1 flex-col overflow-hidden">
        <div className="flex flex-1 flex-col items-center overflow-y-auto px-6 pb-36 pt-4">
          <div className="flex w-full max-w-content flex-col gap-10">
            {!messages.length && (
              <div className="pt-[14vh] text-center">
                <BrandMark className="mx-auto h-14 w-14" />
                <h1 className="mt-5 text-2xl font-semibold tracking-tight">
                  What would you like to find?
                </h1>
                <p className="mt-2 text-sm text-on-surface-variant">
                  Ask as you would ask a person. Cogdex looks only in your documents and saved details.
                </p>
                <div className="mt-6 flex flex-wrap justify-center gap-2">
                  {suggestions.map((text) => (
                    <button
                      key={text}
                      type="button"
                      onClick={() => void send(text)}
                      className="rounded-full border border-outline-variant px-4 py-2 text-sm text-on-surface-variant transition hover:border-primary hover:text-primary"
                    >
                      {text}
                    </button>
                  ))}
                </div>
              </div>
            )}

            <div className="flex flex-col gap-6">
              {messages.map((msg, index) =>
                msg.kind === "user" ? (
                  <div key={index} className="flex justify-end">
                    <div className="max-w-[80%] rounded-[10px] rounded-br-md bg-primary-soft px-5 py-3">
                      <p className="text-base leading-relaxed text-on-surface">{msg.text}</p>
                    </div>
                  </div>
                ) : (
                  <div key={index} className="flex justify-start">
                    <div className="flex max-w-[90%] gap-4">
                      <BrandMark className="mt-0.5 h-7 w-7 flex-shrink-0" />
                      <div className="flex min-w-0 flex-col gap-3 py-0.5">
                        {msg.pending && (
                          <p className="animate-pulse text-sm leading-7 text-on-surface-variant">
                            Looking through your documents…
                          </p>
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
                                <blockquote className="text-sm font-medium text-on-surface">
                                  {quote.line}
                                </blockquote>
                                <figcaption className="mt-1 text-[11px] text-on-surface-variant">
                                  As printed in {docTitle(quote.file)}. Check the original before you
                                  use it.
                                </figcaption>
                              </figure>
                            ))}
                            {!!msg.result.citations?.length && (
                              <div className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1">
                                {msg.result.citations.map((name) =>
                                  name === MEMORY_CITATION ? (
                                    <span
                                      key={name}
                                      title="From your saved details"
                                      className="flex items-center gap-1.5 text-[12.5px] text-memory"
                                    >
                                      <Icon name="auto_awesome" className="text-[14px]" />
                                      From your saved details
                                    </span>
                                  ) : (
                                    <button
                                      key={name}
                                      type="button"
                                      onClick={() => msg.result && togglePreview(name, msg.result)}
                                      title="Show this document"
                                      aria-expanded={preview?.path.split("/").pop() === name}
                                      className="flex items-center gap-1.5 rounded-full border border-outline-variant px-3 py-1 text-[13px] text-primary transition hover:bg-primary-soft"
                                    >
                                      <Icon name="description" className="text-[14px]" />
                                      {docTitle(name)}
                                    </button>
                                  ),
                                )}
                              </div>
                            )}
                          </>
                        )}
                      </div>
                    </div>
                  </div>
                ),
              )}
              {followUps.length > 0 && (
                <div aria-label="Other questions to ask" role="group" className="flex flex-wrap gap-2 pl-11">
                  {followUps.map((text) => (
                    <button
                      key={text}
                      type="button"
                      onClick={() => void send(text)}
                      className="rounded-full border border-outline-variant px-3 py-1 text-[12.5px] text-on-surface-variant transition hover:border-primary hover:text-primary"
                    >
                      {text}
                    </button>
                  ))}
                </div>
              )}
              <div ref={bottomRef} />
            </div>
          </div>
        </div>

        <div className="pointer-events-none absolute bottom-0 left-0 right-0 z-10 flex justify-center bg-gradient-to-t from-background via-background/90 to-transparent px-6 pb-6 pt-10">
          <form onSubmit={onSubmit} className="pointer-events-auto w-full max-w-content">
            <div className="relative flex items-end gap-2 rounded-[10px] border border-outline-variant bg-surface-container-lowest p-2 shadow-lg focus-within:border-primary">
              <div className="relative flex min-h-11 flex-1 items-center">
                <textarea
                  rows={1}
                  value={question}
                  disabled={busy}
                  onChange={(e) => setQuestion(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey) {
                      e.preventDefault();
                      onSubmit(e);
                    }
                  }}
                  placeholder="Ask about your documents…"
                  className="block max-h-[200px] min-h-11 w-full resize-none border-none bg-transparent py-[10px] pl-4 text-base text-on-surface outline-none placeholder:text-on-surface-variant"
                />
              </div>
              <button
                type="submit"
                aria-label="Ask"
                disabled={busy || !question.trim()}
                className="mb-1 flex h-10 w-10 flex-shrink-0 items-center justify-center rounded-lg bg-primary text-on-primary transition hover:bg-primary-container disabled:opacity-40"
              >
                <Icon name="arrow_upward" filled />
              </button>
            </div>
            <div className="mt-2 text-center text-xs text-on-surface-variant">
              Cogdex uses AI and can make mistakes. Check important details in your documents.
            </div>
          </form>
        </div>
      </div>
      {preview && (
        <div className="absolute inset-0 z-20 border-l border-t border-outline-variant/50 lg:static lg:w-[46%] lg:shrink-0">
          <DocumentPreview {...preview} onClose={() => setPreview(null)} />
        </div>
      )}
    </div>
  );
}
