import { z } from "zod";
import { request } from "@/lib/api/account";

const timestamp = z.iso.datetime({ offset: true });
const count = z.number().int().nonnegative();
export const jobStates = ["pending", "running", "succeeded", "failed"] as const;
const jobState = z.enum(jobStates);
const jobCounts = z.record(jobState, count);
const account = z.object({
  id: z.uuid(),
  name: z.string(),
  email: z.string(),
  role: z.enum(["USER", "ADMIN"]),
  status: z.enum(["verified", "unverified", "pending_deletion"]),
});
const accountDetail = account.extend({
  active_sessions: count,
  last_sign_in: timestamp.nullable(),
  can_revoke: z.boolean(),
});
const dataset = z.object({
  id: z.uuid(),
  key: z.string(),
  market: z.string(),
  provider: z.string(),
  capability: z.string(),
  mode: z.enum(["fixture", "pilot", "unqualified"]),
  configured: z.boolean(),
  rights_verified: z.boolean(),
  required_operations: z.array(z.string()),
  status: z.enum([
    "disabled",
    "gated",
    "available",
    "unavailable",
    "stale",
    "failed",
    "quota_deferred",
  ]),
  checked_source_at: timestamp.nullable(),
  latest_observation_at: timestamp.nullable(),
  observation_kind: z.enum(["filing_publication", "quote_as_of"]).nullable(),
  can_toggle: z.boolean(),
});
const provider = z.object({
  key: z.string(),
  name: z.string(),
  enabled: z.boolean(),
  can_suspend: z.boolean(),
  can_resume: z.boolean(),
  budget: z
    .object({
      minute_used: count,
      minute_limit: count,
      day_used: count,
      day_limit: count,
      next_at: timestamp.nullable(),
      maximum_minute: count,
      maximum_day: count,
      minute_override: count.nullable(),
      day_override: count.nullable(),
    })
    .nullable(),
});
const job = z.object({
  id: z.uuid(),
  kind: z.string(),
  state: jobState,
  attempts: count,
  next_at: timestamp.nullable(),
  lease_expired: z.boolean(),
  reason: z.string().nullable(),
  manual_retries: count,
  can_retry: z.boolean(),
});
const overview = z.object({
  checked_at: timestamp,
  ready: z.boolean(),
  jobs: jobCounts,
  ai_enabled: z.boolean(),
  fixture_requests_today: count,
  fixture_tokens_reserved_today: count,
  storage_bytes: count,
  storage_files: count,
  storage_byte_limit: count,
  storage_file_limit: count,
  feedback: z
    .array(z.object({ category: z.string(), created_at: timestamp }))
    .max(5),
  audit: z
    .array(
      z.object({
        action: z.string(),
        target_kind: z.string(),
        reason: z.string(),
        created_at: timestamp,
      }),
    )
    .max(5),
});

export type AdminAccount = z.infer<typeof account>;
export type AdminDataset = z.infer<typeof dataset>;
export type AdminJob = z.infer<typeof job>;
export type AdminProvider = z.infer<typeof provider>;
export type JobState = z.infer<typeof jobState>;
export const pageSize = 15;

function page(offset: number, filters: Record<string, string> = {}) {
  return new URLSearchParams({
    offset: String(offset),
    limit: String(pageSize),
    ...filters,
  });
}

export const readAdminAccess = (signal: AbortSignal) =>
  request("/admin/access", z.object({ allowed: z.literal(true) }), 200, {
    signal,
  });

export const readAdminOverview = (signal: AbortSignal) =>
  request("/admin/overview", overview, 200, { signal });

export const readAdminAccounts = (
  query: string,
  offset: number,
  signal: AbortSignal,
) =>
  request(
    "/admin/accounts?" + page(offset, { q: query }),
    z.object({ items: z.array(account).max(pageSize), total: count }),
    200,
    { signal },
  );

export const readAdminAccount = (id: string, signal: AbortSignal) =>
  request("/admin/accounts/" + z.uuid().parse(id), accountDetail, 200, {
    signal,
  });

export const readAdminData = (offset: number, signal: AbortSignal) =>
  request(
    "/admin/data?" + page(offset),
    z.object({
      providers: z.array(provider).max(pageSize),
      datasets: z.array(dataset).max(pageSize),
      next_offset: count.nullable(),
    }),
    200,
    { signal },
  );

export const readAdminJobs = (
  state: JobState | "",
  offset: number,
  signal: AbortSignal,
) =>
  request(
    "/admin/jobs?" + page(offset, state ? { state } : {}),
    z.object({
      items: z.array(job).max(pageSize),
      counts: jobCounts,
      total: count,
    }),
    200,
    { signal },
  );

function write(
  method: "POST" | "PATCH",
  csrf: string,
  body: object,
): RequestInit {
  return {
    method,
    headers: { "Content-Type": "application/json", "X-FinFetch-CSRF": csrf },
    body: JSON.stringify(body),
  };
}

export const revokeAdminSessions = (id: string, csrf: string, reason: string) =>
  request(
    "/admin/accounts/" + z.uuid().parse(id) + "/revoke-sessions",
    z.object({ revoked: count }),
    200,
    write("POST", csrf, { reason }),
  );

export const changeAdminDataset = (
  row: AdminDataset,
  csrf: string,
  reason: string,
) =>
  request(
    "/admin/datasets/" + row.id,
    z.undefined(),
    204,
    write("PATCH", csrf, {
      reason,
      enabled: !row.configured,
      previous: row.configured,
    }),
  );

export const changeAdminProvider = (
  row: AdminProvider,
  csrf: string,
  reason: string,
) =>
  request(
    "/admin/providers/" + encodeURIComponent(row.key),
    z.undefined(),
    204,
    write("PATCH", csrf, {
      enabled: !row.enabled,
      previous: row.enabled,
      reason,
    }),
  );

export const changeAdminQuota = (
  row: AdminProvider,
  csrf: string,
  minute: number | null,
  day: number | null,
) =>
  request(
    "/admin/providers/" + encodeURIComponent(row.key) + "/quota",
    z.undefined(),
    204,
    write("PATCH", csrf, {
      minute,
      day,
      previous_minute: row.budget?.minute_override ?? null,
      previous_day: row.budget?.day_override ?? null,
      reason: "quota_review",
    }),
  );

const queued = z.object({ queued: z.boolean() });
export const retryAdminJob = (row: AdminJob, csrf: string) =>
  request(
    "/admin/jobs/" + row.id + "/retry",
    queued,
    200,
    write("POST", csrf, {
      attempts: row.attempts,
      reason: "recovery_review",
    }),
  );

export const scheduleAdminCleanup = (csrf: string) =>
  request(
    "/admin/cleanup",
    queued,
    200,
    write("POST", csrf, { reason: "retention_cleanup" }),
  );
