type Props = {
  message: string | null;
  kind?: "ok" | "bad";
};

export function Toast({ message, kind = "ok" }: Props) {
  if (!message) return null;
  return (
    <div
      className={`fixed bottom-6 left-1/2 z-[100] -translate-x-1/2 rounded-xl border px-4 py-3 text-sm shadow-xl ${
        kind === "bad"
          ? "border-error/40 bg-error-container text-on-error-container"
          : "border-outline-variant/30 bg-surface-container-high text-on-surface"
      }`}
    >
      {message}
    </div>
  );
}
