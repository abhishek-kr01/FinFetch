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
export const fileSelection = z.object({
  file_id: uuid,
  page_from: z.int().positive().nullish(),
  page_to: z.int().positive().nullish(),
  sheet: z.string().nullish(),
  cell_range: z.string().nullish(),
});
export const attachment = z.object({
  id: uuid,
  filename: z.string().nullable(),
  label: z.string().nullish(),
  format: z
    .enum(["pdf", "csv", "xlsx", "png", "jpg", "txt", "docx"])
    .nullable(),
  size_bytes: z.int().positive().nullable(),
  state: z.enum(["ready", "unavailable"]),
  details: z
    .object({
      pages: z.int().positive().nullable(),
      sheets: z
        .array(z.object({ name: z.string(), rows: z.int(), columns: z.int() }))
        .nullable(),
      width: z.int().positive().nullable(),
      height: z.int().positive().nullable(),
      lines: z.int().positive().nullable(),
    })
    .nullable(),
  expires_at: stamp.nullable(),
  scope: z.enum(["chat", "library"]).nullish(),
  created_at: stamp.nullish(),
  saved_at: stamp.nullish(),
  updated_at: stamp.nullish(),
  original_available: z.boolean().nullish(),
  selection: fileSelection.nullable(),
});
export const storageUsage = z.object({
  used_bytes: z.int().nonnegative(),
  used_files: z.int().nonnegative(),
  account_bytes: z.int().positive(),
  account_files: z.int().positive(),
});
const fileCollection = z.object({
  items: z.array(attachment).max(100),
  usage: storageUsage,
  enabled: z.boolean(),
});
const filePreview = z.object({
  summary: z.string(),
  text: z.string().nullable(),
  image: z
    .string()
    .max(4194304)
    .regex(/^[A-Za-z0-9+/=]+$/)
    .nullable(),
  image_mime: z.enum(["image/png", "image/jpeg"]).nullable(),
});
const fileImpact = z.object({
  conversations: z.int().nonnegative(),
  saved_responses: z.int().nonnegative(),
});
const attachmentLimits = z.object({
  max_file_bytes: z.int().positive(),
  max_files: z.int().positive(),
  max_total_bytes: z.int().positive(),
  account_bytes: z.int().positive(),
  max_pdf_pages: z.int().positive(),
  max_selection_cells: z.int().positive(),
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
  presentation: z
    .object({
      kind: z.enum(["metric", "table", "chart", "sources"]),
      title: z.string(),
      rows: z
        .array(
          z.object({
            label: z.string(),
            value: z.string().regex(/^-?\d+(?:\.\d+)?$/),
            unit: z.string(),
            scope: z.string(),
            refs: z.array(z.string()).max(60),
          }),
        )
        .max(60),
      citations: z
        .array(
          z.object({ id: z.string(), label: z.string(), details: z.string() }),
        )
        .max(60),
    })
    .refine(
      (data) =>
        new Set(data.citations.map((item) => item.id)).size ===
          data.citations.length &&
        data.rows.every(
          (row) =>
            row.refs.length > 0 &&
            row.refs.every((id) =>
              data.citations.some((item) => item.id === id),
            ),
        ),
    )
    .nullish(),
  suggestions: z
    .array(
      z.object({ question: z.string(), context: researchReference.nullable() }),
    )
    .max(4)
    .optional(),
  can_export: z.boolean().optional(),
  can_save: z.boolean().optional(),
  saved: z.boolean().optional(),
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
  attachments: z.array(attachment).max(3),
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
  attachments: z.boolean(),
  attachment_limits: attachmentLimits,
  grounding: z.literal(false),
});
export type AiContext = z.infer<typeof context>;
export type Conversation = z.infer<typeof conversation>;
export type AiMessage = z.infer<typeof message>;
export type AiRun = z.infer<typeof run>;
export type Presentation = NonNullable<AiRun["presentation"]>;
export type Suggestion = NonNullable<AiRun["suggestions"]>[number];
export type AiStatus = z.infer<typeof status>;
export type AiHistory = z.infer<typeof history>;
export type ResearchReference = z.infer<typeof researchReference>;
export type ResearchLabel = z.infer<typeof researchLabel>;
export type Attachment = z.infer<typeof attachment>;
export type FileSelection = z.infer<typeof fileSelection>;
export type AttachmentLimits = z.infer<typeof attachmentLimits>;
export type AskInput = {
  content: string;
  context_market: z.infer<typeof market> | null;
  research_context?: ResearchReference;
  attachments?: FileSelection[];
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
  head?: string | null,
) {
  const query = cursor
    ? `?${new URLSearchParams(cursor)}`
    : head
      ? `?${new URLSearchParams({ branch: uuid.parse(head) })}`
      : "";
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
export async function exportAiResponse(csrf: string, id: string) {
  const result = await change(
    `/ai/runs/${uuid.parse(id)}/export`,
    z.object({ text: z.string().max(40_000) }),
    200,
    csrf,
    "POST",
  );
  return result.text;
}
export function saveAiResponse(csrf: string, id: string, saved: boolean) {
  if (saved)
    return change(
      `/ai/runs/${uuid.parse(id)}/save`,
      z.undefined(),
      204,
      csrf,
      "DELETE",
    );
  return change(`/ai/runs/${uuid.parse(id)}/save`, run, 200, csrf, "POST");
}
export function createConversation(csrf: string) {
  return change("/conversations", conversation, 201, csrf, "POST");
}
export function uploadAttachment(
  csrf: string,
  conversation: string | null,
  file: File,
) {
  return request("/files", attachment, 201, {
    method: "POST",
    headers: {
      "X-FinFetch-CSRF": csrf,
      ...(conversation === null
        ? { "X-FinFetch-Scope": "library" }
        : { "X-FinFetch-Conversation": uuid.parse(conversation) }),
      "X-FinFetch-Filename": encodeURIComponent(file.name),
      "X-FinFetch-Synthetic": "true",
      "Content-Type": "application/octet-stream",
    },
    body: file,
  });
}
export function readFiles(signal?: AbortSignal) {
  return request("/files", fileCollection, 200, { signal });
}
export async function readAttachment(id: string, signal?: AbortSignal) {
  const result = await request(`/files/${uuid.parse(id)}`, attachment, 200, {
    signal,
  });
  if (result.id !== id) throw new Error("Unexpected file response.");
  return result;
}
export function promoteAttachment(csrf: string, id: string) {
  return change(`/files/${uuid.parse(id)}/save`, attachment, 200, csrf, "POST");
}
export function renameAttachment(csrf: string, id: string, title: string) {
  return change(`/files/${uuid.parse(id)}`, attachment, 200, csrf, "PATCH", {
    title,
  });
}
export function readFileImpact(id: string, signal?: AbortSignal) {
  return request(`/files/${uuid.parse(id)}/impact`, fileImpact, 200, {
    signal,
  });
}
export function previewAttachment(csrf: string, selection: FileSelection) {
  return change(
    `/files/${uuid.parse(selection.file_id)}/preview`,
    filePreview,
    200,
    csrf,
    "POST",
    selection,
  );
}
export async function downloadAttachment(file: Attachment) {
  const response = await fetch(
    `/api/v1/files/${uuid.parse(file.id)}/download`,
    {
      credentials: "same-origin",
      cache: "no-store",
      signal: AbortSignal.timeout(10_000),
    },
  );
  if (
    !response.ok ||
    response.headers.get("content-type") !== "application/octet-stream"
  )
    throw new Error("File is unavailable for download.");
  const data = await response.blob();
  if (
    !data.size ||
    data.size > 3 * 1024 * 1024 ||
    data.size !== file.size_bytes
  )
    throw new Error("Unexpected file download.");
  const url = URL.createObjectURL(data);
  const link = document.createElement("a");
  link.href = url;
  link.download = file.filename ?? "download";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
export function deleteAttachment(csrf: string, id: string, draftOnly = false) {
  return change(
    `/files/${uuid.parse(id)}${draftOnly ? "?draft_only=true" : ""}`,
    z.undefined(),
    204,
    csrf,
    "DELETE",
  );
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
