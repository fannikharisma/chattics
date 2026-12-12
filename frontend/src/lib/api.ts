/**
 * Browser-side API access. Calls this app's proxy, which attaches the token.
 * Never import server-only code here: this file enters the client bundle.
 */
import type { WorkbookIssue } from "./types";

export const SESSION_COOKIE = "chattics_session";
export const SESSION_MAX_AGE_SECONDS = 12 * 60 * 60;

export const FALLBACK_MESSAGE = "Something went wrong. Please try again.";
const UNREACHABLE_MESSAGE =
  "The server could not be reached. Please try again shortly.";

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly fields?: Record<string, string>;
  readonly issues?: WorkbookIssue[];

  constructor(
    status: number,
    code: string,
    message: string,
    fields?: Record<string, string>,
    issues?: WorkbookIssue[],
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.fields = fields;
    this.issues = issues;
  }
}

/** The message to show a person for any caught value. */
export function errorMessage(
  caught: unknown,
  fallback: string = FALLBACK_MESSAGE,
): string {
  return caught instanceof ApiError ? caught.message : fallback;
}

type ErrorEnvelope = {
  error?: {
    code?: string;
    message?: string;
    fields?: Record<string, string>;
    issues?: WorkbookIssue[];
  };
};

export async function readResponse<T>(response: Response): Promise<T> {
  if (!response.ok) {
    const body = (await response
      .json()
      .catch(() => null)) as ErrorEnvelope | null;
    throw new ApiError(
      response.status,
      body?.error?.code ?? "unknown",
      body?.error?.message ?? FALLBACK_MESSAGE,
      body?.error?.fields,
      body?.error?.issues,
    );
  }
  const data = response.status === 204 ? undefined : await response.json();
  return data as T;
}

export async function apiFetch<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const isForm = init.body instanceof FormData;
  const headers = new Headers(init.headers);
  if (!isForm && init.body !== undefined && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      ...init,
      headers,
      cache: "no-store",
    });
  } catch {
    throw new ApiError(503, "backend_unreachable", UNREACHABLE_MESSAGE);
  }

  return readResponse<T>(response);
}

export async function apiDownload(
  path: string,
  filename: string,
): Promise<void> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, { cache: "no-store" });
  } catch {
    throw new ApiError(503, "backend_unreachable", UNREACHABLE_MESSAGE);
  }

  if (!response.ok) {
    await readResponse<never>(response);
    return;
  }

  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}