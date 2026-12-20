import { z } from "zod";
import { request } from "@/lib/api/account";
import { listing, matchesMarket } from "@/lib/api/catalog";

const stamp = z.iso.datetime({ offset: true });
const amount = z.string().regex(/^-?\d+(\.\d+)?([Ee][+-]?\d+)?$/);
const market = z.enum(["US", "IN"]);
const condition = z.object({
  kind: z.enum(["price", "movement"]),
  direction: z.enum(["above", "below"]),
  threshold: amount,
});
const alert = condition.extend({
  id: z.uuid(),
  instrument_id: z.uuid(),
  market,
  currency: z.enum(["USD", "INR"]),
  listing: listing.nullable(),
  enabled: z.boolean(),
  status: z.enum(["active", "paused", "awaiting_data", "unavailable"]),
  last_evaluated_at: stamp.nullable(),
  last_triggered_at: stamp.nullable(),
  data_mode: z.literal("synthetic"),
});
const rules = z.object({
  items: z.array(alert).max(50),
  eligible_markets: z.array(market).max(2),
  email_available: z.literal(false),
});
const notice = condition.extend({
  id: z.uuid(),
  listing: listing.nullable(),
  market,
  currency: z.enum(["USD", "INR"]),
  created_at: stamp,
  read_at: stamp.nullable(),
  observation_at: stamp.nullable(),
  observed_value: amount.nullable(),
  close: amount.nullable(),
  data_mode: z.literal("synthetic"),
});
const inbox = z.object({
  items: z.array(notice).max(25),
  unread_count: z.int().nonnegative(),
  next_cursor: z.uuid().nullable(),
  email_available: z.literal(false),
});
export type RuleCondition = z.infer<typeof condition>;
export type Alert = z.infer<typeof alert>;
export type Notification = z.infer<typeof notice>;

function validListing(row: Alert | Notification) {
  return (
    !row.listing ||
    (matchesMarket(row.listing, row.market) &&
      row.listing.currency === row.currency &&
      (!("instrument_id" in row) ||
        row.listing.instrument_id === row.instrument_id))
  );
}
export async function readAlerts(signal?: AbortSignal) {
  const data = await request("/alerts", rules, 200, { signal });
  if (data.items.some((item) => !validListing(item)))
    throw new Error("Unexpected alert listing.");
  return data;
}
export async function readInbox(
  unread: boolean,
  cursor: string | null,
  signal?: AbortSignal,
  limit = 20,
) {
  const params = new URLSearchParams({
    unread: String(unread),
    limit: String(limit),
  });
  if (cursor) params.set("cursor", cursor);
  const data = await request(`/notifications?${params}`, inbox, 200, {
    signal,
  });
  const ids = data.items.map((item) => item.id);
  if (
    new Set(ids).size !== ids.length ||
    ids.includes(cursor ?? "") ||
    (data.next_cursor !== null && data.next_cursor !== ids.at(-1)) ||
    data.items.some(
      (item) =>
        !validListing(item) ||
        (unread && item.read_at !== null) ||
        (item.listing === null) !== (item.observed_value === null) ||
        (item.observed_value === null) !== (item.observation_at === null) ||
        (item.observed_value === null) !== (item.close === null),
    )
  )
    throw new Error("Unexpected notification data.");
  return data;
}
function mutation<Schema extends z.ZodType>(
  path: string,
  schema: Schema,
  status: number,
  csrf: string,
  method: "POST" | "PATCH" | "DELETE",
  body?: object,
) {
  return request(path, schema, status, {
    method,
    headers: { "Content-Type": "application/json", "X-FinFetch-CSRF": csrf },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}
export function createAlert(
  csrf: string,
  body: RuleCondition & { market: "US" | "IN"; instrument_id: string },
) {
  return mutation("/alerts", alert, 201, csrf, "POST", body);
}
export function updateAlert(
  csrf: string,
  id: string,
  body: { condition?: RuleCondition; enabled?: boolean },
) {
  return mutation(
    `/alerts/${z.uuid().parse(id)}`,
    alert,
    200,
    csrf,
    "PATCH",
    body,
  );
}
export function deleteAlert(csrf: string, id: string) {
  return mutation(
    `/alerts/${z.uuid().parse(id)}`,
    z.undefined(),
    204,
    csrf,
    "DELETE",
  );
}
export function markRead(csrf: string, id: string, read: boolean) {
  return mutation(
    `/notifications/${z.uuid().parse(id)}`,
    z.undefined(),
    204,
    csrf,
    "PATCH",
    { read },
  );
}
