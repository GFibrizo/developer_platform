import type { components, paths } from "./schema";

export type WorkspaceData = components["schemas"]["Workspace"];
export type Strategy = components["schemas"]["Strategy"];
export type Signal = components["schemas"]["Signal"];

type Route = Exclude<keyof paths, "/v1/demo">;
type Payload<T extends Route> =
  paths[T]["post"]["requestBody"]["content"]["application/json"];
type Result<T extends Route> =
  paths[T]["post"]["responses"][200]["content"]["application/json"];

async function request<T>(route: keyof paths, body?: unknown): Promise<T> {
  const response = await fetch("/api" + route, {
    cache: "no-store",
    ...(body
      ? {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        }
      : {}),
  });
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    throw new Error(
      typeof data?.detail === "string"
        ? data.detail
        : "The local API is unavailable. Check that FastAPI is running.",
    );
  }
  return response.json();
}

export const readWorkspace = () => request<WorkspaceData>("/v1/demo");
export const send = <T extends Route>(route: T, data: Payload<T>) =>
  request<Result<T>>(route, data);
