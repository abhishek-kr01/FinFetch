import { z } from "zod";
import { AccountError, request } from "@/lib/api/account";
import { screenSpec } from "@/lib/screener";

const uuid = z.uuid();
const stamp = z.iso.datetime({ offset: true });
const market = z.enum(["US", "IN"]);
const context = z.object({
  market,
  instrument_id: uuid,
  label: z.string(),
  symbol: z.string(),
  exchange: z.string(),
  currency: z.string(),
  data_mode: z.literal("synthetic"),
});
const researchKind = z.enum([
  "market",
  "company",
  "quote",
  "financials",
  "metric",
  "chart",
  "comparison",
  "screener",
  "watchlist",
  "news",
  "reports",
  "events",
  "compound",
  "cagr",
  "sip",
  "return",
  "search",
]);
const researchReference = z
  .object({ kind: researchKind })
  .catchall(z.unknown());
const researchLabel = z.object({
  label: z.string(),
  details: z.array(z.string()).max(10),
  mode: z.enum(["synthetic", "hypothetical"]),
});
const conversation = z.object({
  id: uuid,
  title: z.string().min(1).max(100),
  created_at: stamp,
  updated_at: stamp,
});
export const run = z.object({
  id: uuid,
  conversation_id: uuid,
  prompt_id: uuid,
  response_id: uuid,
  state: z.enum(["queued", "running", "completed", "failed", "cancelled"]),
  failure_code: z.string().nullable(),
  created_at: stamp,
  finished_at: stamp.nullable(),
  revision: z.int().nonnegative(),
  content: z.string().max(4096),
  mode: z.literal("fixture"),
  tool_status: z.string().max(100).optional(),
  screen_proposal: screenSpec.nullable().optional(),
  choices: z
    .array(z.object({ label: z.string(), market, instrument_id: uuid }))
    .max(10)
    .optional(),
});
const message = z.object({
  id: uuid,
  role: z.enum(["user", "assistant"]),
  content: z.string().max(4096),
  created_at: stamp,
  parent_id: uuid.nullable(),
  replaces_id: uuid.nullable(),
  context: context.nullable(),
  run: run.nullable(),
  research: researchLabel.nullable().optional(),
  research_context: researchReference.nullable().optional(),
});
const history = z.object({
  conversation,
  messages: z.array(message).max(50),
  next_before: uuid.nullable(),
  branch: uuid.nullable(),
});
const status = z.object({
  mode: z.enum(["off", "fixture"]),
  contexts: z.array(context).max(2),
  active_run: run.nullable(),
  message_limit: z.int().min(1).max(2000),
  live_inference: z.literal(false),
  research_tools: z.boolean().optional(),
  attachments: z.literal(false),
  grounding: z.literal(false),
});
export type AiContext = z.infer<typeof context>;
export type Conversation = z.infer<typeof conversation>;
export type AiMessage = z.infer<typeof message>;
export type AiRun = z.infer<typeof run>;
export type AiStatus = z.infer<typeof status>;
export type ResearchReference = z.infer<typeof researchReference>;
export type ResearchLabel = z.infer<typeof researchLabel>;
export type AskInput = {
  content: string;
  context_market: z.infer<typeof market> | null;
  research_context?: ResearchReference;
};
export type HistoryCursor = { before: string; branch: string };

export function isActive(
  value: AiRun | null | undefined,
): value is AiRun & { state: "queued" | "running" } {
  return value?.state === "queued" || value?.state === "running";
}

export function readAiStatus(signal?: AbortSignal) {
  return request("/ai/status", status, 200, { signal });
}

export function resolveResearchContext(
  csrf: string,
  context: ResearchReference,
) {
  return request("/ai/context", researchLabel, 200, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-FinFetch-CSRF": csrf },
    body: JSON.stringify(context),
  });
}
export function readConversations(signal?: AbortSignal) {
  return request("/conversations", z.array(conversation).max(50), 200, {
    signal,
  });
}
const path = (id: string) => `/conversations/${uuid.parse(id)}`;
export async function readHistory(
  id: string,
  cursor?: HistoryCursor | null,
  signal?: AbortSignal,
) {
  const query = cursor ? `?${new URLSearchParams(cursor)}` : "";
  const result = await request(path(id) + query, history, 200, { signal });
  if (
    result.conversation.id !== id ||
    result.messages.some(
      (row) =>
        row.run &&
        (row.run.conversation_id !== id || row.run.response_id !== row.id),
    )
  )
    throw new Error("Unexpected conversation response.");
  return result;
}

function change<S extends z.ZodType>(
  url: string,
  schema: S,
  code: number,
  csrf: string,
  method: "POST" | "PATCH" | "DELETE",
  body?: object,
  key?: string,
) {
  return request(url, schema, code, {
    method,
    headers: {
      "X-FinFetch-CSRF": csrf,
      "Content-Type": "application/json",
      ...(key ? { "Idempotency-Key": uuid.parse(key) } : {}),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}
export function createConversation(csrf: string) {
  return change("/conversations", conversation, 201, csrf, "POST");
}
export function renameConversation(csrf: string, id: string, title: string) {
  return change(path(id), conversation, 200, csrf, "PATCH", { title });
}
export function deleteConversation(csrf: string, id: string) {
  return change(path(id), z.undefined(), 204, csrf, "DELETE");
}
export function sendMessage(
  csrf: string,
  id: string,
  body: AskInput,
  key: string,
) {
  return change(`${path(id)}/messages`, run, 202, csrf, "POST", body, key);
}
export function editMessage(
  csrf: string,
  id: string,
  messageId: string,
  body: AskInput,
  key: string,
) {
  return change(
    `${path(id)}/messages/${uuid.parse(messageId)}/edit`,
    run,
    202,
    csrf,
    "POST",
    body,
    key,
  );
}
export function regenerateMessage(
  csrf: string,
  id: string,
  messageId: string,
  key: string,
) {
  return change(
    `${path(id)}/messages/${uuid.parse(messageId)}/regenerate`,
    run,
    202,
    csrf,
    "POST",
    undefined,
    key,
  );
}
export function cancelRun(csrf: string, id: string) {
  return change(`/ai/runs/${uuid.parse(id)}/cancel`, run, 200, csrf, "POST");
}

// Each bounded event includes the authoritative persisted result. A reconnect
// may return a snapshot or terminal state; it never submits another question.
export async function streamRun(
  id: string,
  signal: AbortSignal,
  receive: (value: AiRun) => void,
) {
  const response = await fetch(`/api/v1/ai/runs/${uuid.parse(id)}/stream`, {
    signal,
    credentials: "same-origin",
    cache: "no-store",
    headers: { Accept: "text/event-stream" },
  });
  if (response.status === 401 || response.status === 403)
    throw new AccountError("Sign in to continue.", "sign_in_required");
  if (
    !response.ok ||
    !response.body ||
    !response.headers.get("content-type")?.includes("text/event-stream")
  )
    throw new Error(
      "Could not connect to the response. Reconnect to check its status.",
    );
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let revision = -1;
  try {
    for (;;) {
      const chunk = await reader.read();
      if (chunk.done) break;
      buffer += decoder.decode(chunk.value, { stream: true });
      if (buffer.length > 65_536) throw new Error("Invalid response stream.");
      let boundary = buffer.indexOf("\n\n");
      while (boundary !== -1) {
        const frame = buffer.slice(0, boundary);
        buffer = buffer.slice(boundary + 2);
        boundary = buffer.indexOf("\n\n");
        const data = frame
          .split("\n")
          .filter((line) => line.startsWith("data: "))
          .map((line) => line.slice(6))
          .join("\n");
        if (!data) continue;
        const value = run.parse(JSON.parse(data));
        if (value.id !== id || value.revision < revision)
          throw new Error("Invalid response stream.");
        revision = value.revision;
        receive(value);
      }
    }
  } finally {
    await reader.cancel().catch(() => undefined);
    reader.releaseLock();
  }
}
