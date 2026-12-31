export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

/**
 * The reply itself. One that took over 20 seconds arrives wrapped, with its real
 * status inside: see src/cogdex/keepalive.py.
 */
export function onTime<T>(payload: unknown): T {
  if (!payload || typeof payload !== "object" || !("late_status" in payload)) return payload as T;
  const { late_status: status, late_body: body } = payload as {
    late_status: number;
    late_body: { detail?: unknown } | null;
  };
  if (status >= 400) {
    const detail = typeof body?.detail === "string" ? body.detail : "Something went wrong. Try again.";
    throw new ApiError(detail, status);
  }
  return body as T;
}
