import { z } from "zod";
import { savedScreen } from "@/lib/screener";
import { savedComparison } from "@/lib/comparison";

const theme = z.enum(["system", "light", "dark"]);
const opaque = z.string().regex(/^[A-Za-z0-9_-]{43}$/);
const requestId = z.string().regex(/^[a-f0-9]{32}$/);
const profile = z.object({
  name: z.string(),
  email: z.email(),
  verified: z.boolean(),
  has_password: z.boolean(),
  google_linked: z.boolean(),
  welcome_pending: z.boolean(),
  theme,
  email_alerts: z.boolean(),
});
const context = z
  .object({
    fixtures: z.boolean(),
    email_auth: z.boolean().default(false),
    google_oauth: z.boolean().default(false),
    csrf: z.string().regex(/^(?:[a-f0-9]{64})?$/),
    account: profile.nullable(),
    session_scope: z.uuid().nullable(),
  })
  .refine(
    ({ fixtures, email_auth, google_oauth, csrf, account, session_scope }) =>
      (account === null) === (session_scope === null) &&
      (fixtures || email_auth || google_oauth
        ? Boolean(csrf)
        : !csrf && account === null),
  );
const session = z.object({
  id: z.uuid(),
  last_active: z.iso.datetime({ offset: true }),
  current: z.boolean(),
});
const problem = z.object({
  code: z.string(),
  message: z.string(),
  request_id: requestId,
});
const checkEmail = z.object({ status: z.literal("check_email") });

export type AccountProfile = z.infer<typeof profile>;
export type AccountContext = z.infer<typeof context>;

const signedOut = z.undefined();
const sessions = z.array(session);
const writes = {
  "/auth/login": [profile, 200],
  "/auth/register": [checkEmail, 202],
  "/auth/forgot": [checkEmail, 202],
  "/auth/resend-verification": [checkEmail, 202],
  "/auth/verify": [z.object({ signed_in: z.boolean() }), 200],
  "/auth/reset": [signedOut, 204],
  "/auth/logout": [signedOut, 204],
  "/auth/logout-all": [signedOut, 204],
  "/auth/google/start": [
    z.object({
      state: opaque,
      authorization_url: z
        .url()
        .refine((value) => {
          const url = new URL(value);
          return (
            url.origin === "https://accounts.google.com" &&
            url.pathname === "/o/oauth2/v2/auth" &&
            !url.username &&
            !url.password
          );
        })
        .optional(),
    }),
    200,
  ],
  "/auth/google/fixture/authorize": [z.object({ code: opaque }), 200],
  "/auth/google/fixture/cancel": [z.undefined(), 204],
  "/auth/google/callback": [
    z.object({ status: z.enum(["linked", "signed_in", "delete_confirm"]) }),
    200,
  ],
  "/auth/fixture/message": [
    z.object({
      link: z
        .string()
        .regex(/^\/account\/(verify|reset)#token=[A-Za-z0-9_-]{43}$/)
        .nullable(),
    }),
    200,
  ],
  "/me": [profile, 200],
  "/me/password": [z.undefined(), 204],
  "/me/welcome": [z.undefined(), 204],
  "/research/saved-screens": [savedScreen, 201],
  "/research/saved-comparisons": [savedComparison, 201],
} as const;

export type AccountWrite =
  | keyof typeof writes
  | `/auth/fixture/message?purpose=${"verify" | "reset"}`
  | `/me/sessions/${string}`;
export type WriteResult<Path extends AccountWrite> = Path extends "/me"
  ? AccountProfile | { status: "cleanup_pending" }
  : Path extends keyof typeof writes
    ? z.infer<(typeof writes)[Path][0]>
    : Path extends `/auth/fixture/message?${string}`
      ? z.infer<(typeof writes)["/auth/fixture/message"][0]>
      : undefined;
const deleted = z.object({ status: z.literal("cleanup_pending") });

export class AccountError extends Error {
  constructor(
    message: string,
    readonly code: string,
    readonly retryAfter = 0,
    readonly requestId?: string,
  ) {
    super(message);
  }
}

export async function request<Schema extends z.ZodType>(
  path: string,
  schema: Schema,
  status: number,
  init: RequestInit = {},
): Promise<z.output<Schema>> {
  const timeout = AbortSignal.timeout(10_000);
  const response = await fetch(`/api/v1${path}`, {
    ...init,
    cache: "no-store",
    credentials: "same-origin",
    signal: init.signal ? AbortSignal.any([init.signal, timeout]) : timeout,
  });
  const id = requestId.safeParse(response.headers.get("X-Request-ID")).data;
  const payload: unknown =
    response.status === 204
      ? undefined
      : await response.json().catch(() => undefined);
  if (!response.ok) {
    const failure = problem.safeParse(payload);
    const seconds = Number(response.headers.get("Retry-After"));
    throw new AccountError(
      failure.data?.message ?? "Account services are unavailable. Try again.",
      failure.data?.code ?? "unavailable",
      Number.isInteger(seconds) && seconds > 0 && seconds <= 3600 ? seconds : 0,
      id ?? failure.data?.request_id,
    );
  }
  const decoded = schema.safeParse(payload);
  if (!decoded.success || response.status !== status) {
    throw new AccountError(
      "Account services returned an unexpected response. Try again.",
      "invalid_response",
      0,
      id,
    );
  }
  return decoded.data;
}

export function readAccountContext(signal?: AbortSignal) {
  return request("/auth/context", context, 200, { signal });
}

export function readAccountSessions(signal?: AbortSignal) {
  return request("/me/sessions", sessions, 200, { signal });
}

export function readSavedScreens(signal?: AbortSignal) {
  return request("/research/saved-screens", z.array(savedScreen).max(50), 200, {
    signal,
  });
}

export function readSavedComparisons(signal?: AbortSignal) {
  return request(
    "/research/saved-comparisons",
    z.array(savedComparison).max(50),
    200,
    { signal },
  );
}

export function writeAccount<Path extends AccountWrite>(
  path: Path,
  csrf: string,
  body?: object,
  method: "POST" | "PATCH" | "DELETE" = "POST",
): Promise<WriteResult<Path>> {
  const init: RequestInit = {
    method,
    headers: { "Content-Type": "application/json", "X-FinFetch-CSRF": csrf },
    body: body === undefined ? undefined : JSON.stringify(body),
  };
  const base = path.split("?")[0] as keyof typeof writes;
  const [schema, status] = path.startsWith("/me/sessions/")
    ? ([z.undefined(), 204] as const)
    : path === "/me" && method === "DELETE"
      ? ([deleted, 202] as const)
      : writes[base];
  return request(path, schema, status, init) as Promise<WriteResult<Path>>;
}

export function errorMessage(error: unknown): string {
  if (!(error instanceof AccountError))
    return "Account services are unavailable. Try again.";
  return error.code === "validation_error"
    ? "Check the fields and try again."
    : error.message;
}
