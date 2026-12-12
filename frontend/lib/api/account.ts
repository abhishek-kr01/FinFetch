export type AccountTheme = "system" | "light" | "dark";

export type AccountProfile = {
  name: string;
  email: string;
  verified: boolean;
  has_password: boolean;
  google_linked: boolean;
  welcome_pending: boolean;
  theme: AccountTheme;
  email_alerts: boolean;
};

export type AccountContext = {
  fixtures: boolean;
  csrf: string;
  account: AccountProfile | null;
};

export type AccountSession = {
  id: string;
  last_active: string;
  current: boolean;
};

export class AccountError extends Error {
  constructor(
    message: string,
    readonly code: string,
    readonly retryAfter: number,
  ) {
    super(message);
  }
}

export async function accountRequest<T>(
  path: string,
  options: {
    method?: "POST" | "PATCH" | "DELETE";
    body?: object;
    csrf?: string;
  } = {},
): Promise<T> {
  const response = await fetch(`/api/v1${path}`, {
    method: options.method ?? "GET",
    cache: "no-store",
    credentials: "same-origin",
    signal: AbortSignal.timeout(10_000),
    headers: options.method
      ? {
          "Content-Type": "application/json",
          "X-FinFetch-CSRF": options.csrf ?? "",
        }
      : undefined,
    body: options.body === undefined ? undefined : JSON.stringify(options.body),
  });
  if (!response.ok) {
    const problem: { code?: string; message?: string } = await response
      .json()
      .catch(() => ({}));
    throw new AccountError(
      problem.message ?? "Account services are unavailable. Try again.",
      problem.code ?? "unavailable",
      Number(response.headers.get("Retry-After")) || 0,
    );
  }
  return response.status === 204
    ? (undefined as T)
    : ((await response.json()) as T);
}

export function errorMessage(error: unknown): string {
  return error instanceof AccountError && error.code !== "validation_error"
    ? error.message
    : error instanceof AccountError
      ? "Check the fields and try again."
      : "Account services are unavailable. Try again.";
}
