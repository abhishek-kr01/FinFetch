import { z } from "zod";
import { request } from "@/lib/api/account";
import { comparisonSpec } from "@/lib/comparison";
import { screenSpec } from "@/lib/screener";
import { attachment, storageUsage } from "@/lib/api/ai";

export const kinds = [
  "screener",
  "comparison",
  "news",
  "report",
  "note",
  "response",
  "chat",
  "file",
] as const;
const kind = z.enum(kinds);
const stamp = z.iso.datetime({ offset: true });
const item = z
  .object({
    kind,
    id: z.uuid(),
    title: z.string(),
    saved_at: stamp.nullable(),
    updated_at: stamp.nullable(),
    available: z.boolean(),
    markets: z.array(z.enum(["US", "IN"])).max(2),
    mode: z.enum(["real", "synthetic"]).nullable(),
    metadata: z.array(z.string()),
    source_url: z.url().nullable(),
    screen: screenSpec.nullable(),
    comparison: comparisonSpec.nullable(),
    content: z.string().max(4000).nullable(),
    conversation_id: z.uuid().nullable(),
    response_id: z.uuid().nullable(),
    file: attachment.nullable(),
  })
  .refine((row) => {
    if (row.kind === "file")
      return (
        row.file?.id === row.id &&
        row.file.state === (row.available ? "ready" : "unavailable") &&
        !row.source_url &&
        !row.screen &&
        !row.comparison &&
        !row.content &&
        !row.conversation_id &&
        !row.response_id
      );
    if (row.file || !row.saved_at || !row.updated_at) return false;
    if (!row.available)
      return (
        !row.source_url &&
        !row.screen &&
        !row.comparison &&
        !row.content &&
        !row.conversation_id &&
        !row.response_id &&
        !row.metadata.length &&
        !row.markets.length
      );
    if (row.source_url) {
      const url = new URL(row.source_url);
      if (
        row.mode !== "real" ||
        url.protocol !== "https:" ||
        url.port ||
        url.username ||
        url.password
      )
        return false;
      if (row.kind === "report")
        return (
          row.markets[0] === "US" &&
          url.hostname === "www.sec.gov" &&
          /^\/Archives\/edgar\/data\/\d+\/\d{18}\/[A-Za-z0-9][A-Za-z0-9._-]*\.html?$/i.test(
            url.pathname,
          )
        );
      if (row.kind === "news")
        return row.markets[0] === "US"
          ? url.hostname === "www.federalreserve.gov"
          : ["rbi.org.in", "www.rbi.org.in"].includes(url.hostname);
      return false;
    }
    if (row.kind === "screener") return Boolean(row.screen);
    if (row.kind === "comparison") return Boolean(row.comparison);
    if (row.kind === "note") return row.content !== null;
    if (row.kind === "chat") return row.conversation_id === row.id;
    if (row.kind === "response")
      return Boolean(row.conversation_id && row.response_id);
    return row.mode === "synthetic";
  });
const page = z.object({
  items: z.array(item).max(25),
  counts: z.record(kind, z.int().nonnegative()),
  total: z.int().nonnegative(),
  all_count: z.int().nonnegative(),
  file_counts: z.object({
    all: z.int().nonnegative(),
    library: z.int().nonnegative(),
    chat: z.int().nonnegative(),
  }),
  storage: storageUsage,
  files_enabled: z.boolean(),
  next_cursor: z.string().max(60).nullable(),
});

export type LibraryItem = z.infer<typeof item>;
export type LibraryKind = z.infer<typeof kind>;
export type Category = LibraryKind | "all";
export type Sort = "updated" | "saved" | "title" | "size";
export type FileFilter = "all" | "library" | "chat";

export function readLibrary(
  category: Category,
  q: string,
  sort: Sort,
  cursor: string | null,
  signal: AbortSignal,
  fileScope: FileFilter = "all",
) {
  const query = new URLSearchParams({
    category,
    q,
    sort,
    file_scope: fileScope,
  });
  if (cursor) query.set("cursor", cursor);
  return request(`/library?${query}`, page, 200, { signal });
}

const path = (row: Pick<LibraryItem, "kind" | "id">) =>
  `/library/${kind.parse(row.kind)}/${z.uuid().parse(row.id)}`;

export async function readLibraryItem(
  row: Pick<LibraryItem, "kind" | "id">,
  signal?: AbortSignal,
) {
  const result = await request(path(row), item, 200, { signal });
  if (result.id !== row.id || result.kind !== row.kind)
    throw new Error("Unexpected saved item.");
  return result;
}

function mutation(csrf: string, method: string, body?: object) {
  return {
    method,
    headers: { "X-FinFetch-CSRF": csrf, "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  };
}

export function saveNote(
  csrf: string,
  title: string,
  content: string,
  id?: string,
) {
  return request(
    id ? `/library/notes/${z.uuid().parse(id)}` : "/library/notes",
    item,
    id ? 200 : 201,
    mutation(csrf, id ? "PUT" : "POST", { title, content }),
  );
}

export function renameLibraryItem(
  csrf: string,
  row: LibraryItem,
  title: string,
) {
  return request(
    path(row),
    z.undefined(),
    204,
    mutation(csrf, "PATCH", { title }),
  );
}

export function removeLibraryItem(csrf: string, row: LibraryItem) {
  return request(path(row), z.undefined(), 204, mutation(csrf, "DELETE"));
}

export function readReportBookmarks(signal: AbortSignal) {
  return request("/library/report-bookmarks", z.array(z.uuid()).max(500), 200, {
    signal,
  });
}

export function writeReportBookmark(csrf: string, id: string, saved: boolean) {
  return request(
    `/library/report-bookmarks/${z.uuid().parse(id)}`,
    z.undefined(),
    204,
    mutation(csrf, saved ? "PUT" : "DELETE"),
  );
}
