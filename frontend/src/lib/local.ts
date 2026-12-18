export function actor() {
  return localStorage.getItem("platform-actor") || "maintainer";
}
export async function api<T>(
  path: string,
  payload?: unknown,
  key?: string,
): Promise<T> {
  const response = await fetch("/api/v1/" + path, {
    cache: "no-store",
    method: payload ? "POST" : "GET",
    headers: {
      "X-Workspace": "local",
      "X-Local-Actor": actor(),
      "Content-Type": "application/json",
      ...(key ? { "Idempotency-Key": key } : {}),
    },
    body: payload ? JSON.stringify(payload) : undefined,
    signal: AbortSignal.timeout(5000),
  });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    if (Array.isArray(body?.detail)) {
      throw Error(
        body.detail
          .map(
            (issue: { loc: string[]; msg: string }) =>
              issue.loc.slice(1).join(".").replaceAll("_", " ") +
              " — " +
              issue.msg,
          )
          .join(". "),
      );
    }
    throw Error(
      typeof body?.detail === "string"
        ? body.detail
        : "The local API is unavailable.",
    );
  }
  return response.json();
}
