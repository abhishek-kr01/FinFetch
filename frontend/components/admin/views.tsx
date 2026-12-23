"use client";

import { useState, type ReactNode } from "react";
import {
  useQuery,
  useQueryClient,
  type UseQueryResult,
} from "@tanstack/react-query";
import {
  Dialog,
  Feedback,
  Field,
  Submit,
  useAction,
} from "@/components/account/controls";
import { PageState } from "@/components/page-state";
import {
  changeAdminDataset,
  changeAdminProvider,
  changeAdminQuota,
  jobStates,
  pageSize,
  readAdminAccount,
  readAdminAccounts,
  readAdminData,
  readAdminJobs,
  readAdminOverview,
  revokeAdminSessions,
  retryAdminJob,
  scheduleAdminCleanup,
  type AdminAccount,
  type AdminDataset,
  type AdminProvider,
  type JobState,
} from "@/lib/api/admin";

type AdminProps = { scope: string; csrf: string };
const panel = "panel min-w-0 space-y-3 p-4 sm:p-5";
const reasonLabels = {
  account_support: "Account support",
  session_security: "Session security",
  rights_reviewed: "Source rights reviewed",
  data_quality: "Data quality",
  operational_review: "Operational review",
  provider_outage: "Provider outage or access concern",
  quota_review: "Free request budget review",
  recovery_review: "Failure reviewed",
  retention_cleanup: "Scheduled retention cleanup",
} as const;
type Reason = keyof typeof reasonLabels;
const actionLabels: Record<string, string> = {
  grant_admin: "Local administrator role granted",
  revoke_admin: "Local administrator role removed",
  revoke_sessions: "Sessions revoked",
  enable_dataset: "Dataset enabled",
  disable_dataset: "Dataset disabled",
  suspend_provider: "Provider suspended",
  resume_provider: "Provider resumed",
  change_quota: "Provider quota updated",
  retry_job: "Job retry queued",
  schedule_cleanup: "Cleanup queued",
};
const knownStates: Record<string, string> = {
  pending: "Pending",
  running: "Running",
  succeeded: "Succeeded",
  failed: "Failed",
  quota_deferred: "Quota deferred",
  pending_deletion: "Pending deletion",
};
function label(value: string) {
  return knownStates[value] ?? value.replaceAll(/[_-]/g, " ");
}
const timeFormat = new Intl.DateTimeFormat("en", {
  dateStyle: "medium",
  timeStyle: "short",
  timeZone: "UTC",
});

function Time({ value }: { value: string | null }) {
  return value ? (
    <time dateTime={value}>{timeFormat.format(new Date(value))} UTC</time>
  ) : (
    "Unavailable"
  );
}

function Amount({ value }: { value: number }) {
  return value.toLocaleString();
}

function Read<T>({
  query,
  children,
}: {
  query: UseQueryResult<T>;
  children: (data: T) => ReactNode;
}) {
  if (query.isError)
    return (
      <PageState
        announcement="alert"
        action={
          <button
            type="button"
            className="control"
            onClick={() => void query.refetch()}
          >
            Refresh
          </button>
        }
      >
        This view is unavailable. Refresh to check your access and load current
        information.
      </PageState>
    );
  if (!query.isSuccess)
    return <PageState announcement="status">Loading…</PageState>;
  return children(query.data);
}

function Pagination({
  offset,
  next,
  change,
}: {
  offset: number;
  next: boolean;
  change: (n: number) => void;
}) {
  if (!offset && !next) return null;
  return (
    <nav
      aria-label="Results pages"
      className="flex flex-wrap items-center gap-2"
    >
      <button
        type="button"
        className="control"
        disabled={offset === 0}
        onClick={() => change(offset - pageSize)}
      >
        Previous
      </button>
      <span aria-live="polite" className="secondary-text text-sm">
        Page {Math.floor(offset / pageSize) + 1}
      </span>
      <button
        type="button"
        className="control"
        disabled={!next || offset + pageSize > 10_000}
        onClick={() => change(offset + pageSize)}
      >
        Next
      </button>
    </nav>
  );
}

function Confirmation({
  children,
  reasons,
  submit,
  close,
  confirm,
  fields,
}: {
  children: ReactNode;
  reasons: readonly Reason[];
  submit: string;
  close: () => void;
  confirm: (reason: Reason) => Promise<void>;
  fields?: ReactNode;
}) {
  const action = useAction();
  const [reason, setReason] = useState("");
  return (
    <form
      className="space-y-4"
      onSubmit={(event) => {
        event.preventDefault();
        const selected = reasons.find((value) => value === reason);
        if (!selected || action.busy) return;
        void action.run(async () => {
          await confirm(selected);
          close();
        });
      }}
    >
      <p className="secondary-text">{children}</p>
      {fields}
      <label className="block space-y-1 text-sm font-medium">
        <span>Reason</span>
        <select
          className="field"
          required
          value={reason}
          onChange={(event) => setReason(event.target.value)}
        >
          <option value="">Select a reason</option>
          {reasons.map((value) => (
            <option key={value} value={value}>
              {reasonLabels[value]}
            </option>
          ))}
        </select>
      </label>
      <Feedback error>{action.error}</Feedback>
      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          className="control"
          onClick={close}
          disabled={action.busy}
        >
          Cancel
        </button>
        <Submit busy={action.busy} disabled={!reason || action.seconds > 0}>
          {submit}
        </Submit>
      </div>
    </form>
  );
}

function useAdminQuery<T>(
  scope: string,
  key: readonly (string | number)[],
  load: (signal: AbortSignal) => Promise<T>,
) {
  return useQuery({
    queryKey: ["account", "admin", scope, ...key],
    queryFn: ({ signal }) => load(signal),
    gcTime: 0,
  });
}

export function AdminOverview({ scope }: AdminProps) {
  const query = useAdminQuery(scope, ["overview"], readAdminOverview);
  return (
    <Read query={query}>
      {(data) => (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="secondary-text text-sm">
              Checked <Time value={data.checked_at} />
            </p>
            <button
              type="button"
              className="control"
              onClick={() => void query.refetch()}
            >
              Refresh overview
            </button>
          </div>
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <section className={panel}>
              <h2 className="font-semibold">System readiness</h2>
              <p className="text-xl font-semibold">
                {data.ready ? "Ready" : "Unavailable"}
              </p>
              <p className="secondary-text text-sm">
                Local database and schema
              </p>
            </section>
            <section className={panel}>
              <h2 className="font-semibold">Current jobs</h2>
              <dl className="grid grid-cols-2 gap-2 text-sm">
                {jobStates.map((state) => (
                  <div key={state}>
                    <dt className="secondary-text">{label(state)}</dt>
                    <dd className="font-semibold">
                      <Amount value={data.jobs[state]} />
                    </dd>
                  </div>
                ))}
              </dl>
            </section>
            <section className={panel}>
              <h2 className="font-semibold">AI usage</h2>
              {data.ai_enabled ? (
                <p className="text-sm">
                  <Amount value={data.fixture_requests_today} /> fixture
                  requests and{" "}
                  <Amount value={data.fixture_tokens_reserved_today} /> reserved
                  tokens today (UTC)
                </p>
              ) : (
                <p className="text-sm">AI fixtures disabled</p>
              )}
              <p className="secondary-text text-sm">Live usage unavailable</p>
            </section>
            <section className={panel}>
              <h2 className="font-semibold">Attachment storage</h2>
              <p className="text-sm">
                <Amount value={data.storage_files} /> of{" "}
                <Amount value={data.storage_file_limit} /> files
              </p>
              <p className="secondary-text text-sm">
                <Amount value={data.storage_bytes} /> of{" "}
                <Amount value={data.storage_byte_limit} /> bytes
              </p>
            </section>
          </div>
          <div className="grid gap-3 lg:grid-cols-2">
            <section className={panel}>
              <h2 className="font-semibold">Recent admin activity</h2>
              {data.audit.length ? (
                <ul className="space-y-2 text-sm">
                  {data.audit.map((entry, index) => (
                    <li key={index} className="space-y-1">
                      <p>
                        {actionLabels[entry.action] ?? "Administrative action"}
                      </p>
                      <p className="secondary-text">
                        <Time value={entry.created_at} /> ·{" "}
                        {reasonLabels[entry.reason as Reason] ??
                          "Local operator"}
                      </p>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="secondary-text text-sm">
                  No administrative changes recorded.
                </p>
              )}
            </section>
            <section className={panel}>
              <h2 className="font-semibold">Recent product feedback</h2>
              {data.feedback.length ? (
                <ul className="space-y-2 text-sm">
                  {data.feedback.map((entry, index) => (
                    <li key={index} className="flex flex-wrap gap-x-2">
                      <span className="capitalize">{entry.category}</span>
                      <span className="secondary-text">
                        <Time value={entry.created_at} />
                      </span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="secondary-text text-sm">No feedback received.</p>
              )}
            </section>
          </div>
        </>
      )}
    </Read>
  );
}

function AccountDetail({
  scope,
  csrf,
  account,
  close,
  done,
}: AdminProps & {
  account: AdminAccount;
  close: () => void;
  done: (message: string) => void;
}) {
  const query = useAdminQuery(scope, ["account", account.id], (signal) =>
    readAdminAccount(account.id, signal),
  );
  return (
    <Read query={query}>
      {(details) => (
        <>
          <dl className="grid grid-cols-2 gap-3 text-sm">
            <div>
              <dt className="secondary-text">Account</dt>
              <dd className="wrap-anywhere">{details.email}</dd>
            </div>
            <div>
              <dt className="secondary-text">Status</dt>
              <dd className="capitalize">{label(details.status)}</dd>
            </div>
            <div>
              <dt className="secondary-text">Active sessions</dt>
              <dd>{details.active_sessions}</dd>
            </div>
            <div>
              <dt className="secondary-text">Last sign-in</dt>
              <dd>
                <Time value={details.last_sign_in} />
              </dd>
            </div>
          </dl>
          {details.can_revoke ? (
            <Dialog title="Revoke sessions" trigger="Revoke sessions">
              {(closeConfirm) => (
                <Confirmation
                  close={closeConfirm}
                  reasons={["account_support", "session_security"]}
                  submit="Confirm revocation"
                  confirm={async (reason) => {
                    const result = await revokeAdminSessions(
                      details.id,
                      csrf,
                      reason,
                    );
                    closeConfirm();
                    close();
                    done(
                      result.revoked
                        ? "Account sessions revoked."
                        : "No active sessions to revoke.",
                    );
                  }}
                >
                  {details.name} will need to sign in again on all devices.
                </Confirmation>
              )}
            </Dialog>
          ) : (
            <p className="secondary-text text-sm">
              Session revocation is unavailable for this account.
            </p>
          )}
          <button type="button" className="control" onClick={close}>
            Close
          </button>
        </>
      )}
    </Read>
  );
}

export function AdminAccounts({ scope, csrf }: AdminProps) {
  const [draft, setDraft] = useState("");
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const [notice, setNotice] = useState("");
  const cache = useQueryClient();
  const query = useAdminQuery(scope, ["users", search, offset], (signal) =>
    readAdminAccounts(search, offset, signal),
  );
  return (
    <>
      <form
        className="flex max-w-xl flex-wrap items-end gap-2 [&>div]:flex-1 [&>div]:min-w-[11rem]"
        onSubmit={(event) => {
          event.preventDefault();
          setOffset(0);
          setSearch(draft.trim());
          setNotice("");
        }}
      >
        <Field
          label="Search name or masked email"
          type="search"
          value={draft}
          maxLength={80}
          autoComplete="off"
          onChange={(event) => setDraft(event.target.value)}
        />
        <button type="submit" className="control" data-variant="primary">
          Search
        </button>
        {search && (
          <button
            type="button"
            className="control"
            onClick={() => {
              setDraft("");
              setSearch("");
              setOffset(0);
              setNotice("");
            }}
          >
            Clear
          </button>
        )}
      </form>
      <Feedback>{notice}</Feedback>
      <Read query={query}>
        {({ items, total }) => (
          <>
            {items.length ? (
              <ul className="panel divide-y divide-[var(--divider)]">
                {items.map((item) => (
                  <li
                    key={item.id}
                    className="grid min-w-0 gap-2 p-3 sm:grid-cols-[minmax(0,1fr)_8rem_auto] sm:items-center sm:p-4"
                  >
                    <div className="min-w-0 wrap-anywhere">
                      <p className="font-medium">{item.name}</p>
                      <p className="secondary-text text-sm">{item.email}</p>
                    </div>
                    <div className="flex flex-wrap gap-x-2 text-sm">
                      <span>{item.role === "ADMIN" ? "Admin" : "User"}</span>
                      <span className="secondary-text capitalize">
                        {label(item.status)}
                      </span>
                    </div>
                    <div>
                      <Dialog
                        title={item.name}
                        trigger="Details"
                        triggerLabel={"Details for " + item.name}
                        drawer
                      >
                        {(close) => (
                          <AccountDetail
                            scope={scope}
                            csrf={csrf}
                            account={item}
                            close={close}
                            done={(message) => {
                              setNotice(message);
                              void cache.invalidateQueries({
                                queryKey: ["account", "admin", scope],
                              });
                            }}
                          />
                        )}
                      </Dialog>
                    </div>
                  </li>
                ))}
              </ul>
            ) : (
              <PageState announcement="status">
                No accounts match this search.
              </PageState>
            )}
            <Pagination
              offset={offset}
              next={offset + pageSize < total}
              change={setOffset}
            />
          </>
        )}
      </Read>
    </>
  );
}

function DatasetAction({
  item,
  csrf,
  done,
}: {
  item: AdminDataset;
  csrf: string;
  done: (message: string) => void;
}) {
  const verb = item.configured ? "Disable" : "Enable";
  return (
    <Dialog
      trigger={verb}
      title={verb + " dataset"}
      triggerLabel={verb + " " + item.key}
      drawer
    >
      {(close) => (
        <Confirmation
          close={close}
          reasons={
            item.configured
              ? ["data_quality", "operational_review"]
              : ["rights_reviewed"]
          }
          submit={verb + " dataset"}
          confirm={async (reason) => {
            await changeAdminDataset(item, csrf, reason);
            done(item.configured ? "Dataset disabled." : "Dataset enabled.");
          }}
        >
          {item.configured ? "Disable" : "Enable"} {item.key} for {item.market}.
          Current source permissions and environment gates still apply.
        </Confirmation>
      )}
    </Dialog>
  );
}

function QuotaForm({
  provider,
  csrf,
  close,
  done,
}: {
  provider: AdminProvider;
  csrf: string;
  close: () => void;
  done: (message: string) => void;
}) {
  const budget = provider.budget;
  const [minute, setMinute] = useState(
    budget?.minute_override?.toString() ?? "",
  );
  const [day, setDay] = useState(budget?.day_override?.toString() ?? "");
  if (!budget) return null;
  return (
    <Confirmation
      close={close}
      reasons={["quota_review"]}
      submit="Apply limits"
      fields={
        <div className="space-y-3">
          <Field
            label="Requests per minute"
            type="number"
            min={1}
            max={budget.maximum_minute}
            step={1}
            placeholder={String(budget.maximum_minute)}
            value={minute}
            onChange={(event) => setMinute(event.target.value)}
          />
          <Field
            label="Requests per day"
            type="number"
            min={1}
            max={budget.maximum_day}
            step={1}
            placeholder={String(budget.maximum_day)}
            value={day}
            onChange={(event) => setDay(event.target.value)}
          />
        </div>
      }
      confirm={async () => {
        await changeAdminQuota(
          provider,
          csrf,
          minute ? Number(minute) : null,
          day ? Number(day) : null,
        );
        done("Provider quota updated.");
      }}
    >
      Set lower limits within the existing free request budget. Leave a field
      blank to restore its default. Used requests and cooldowns are preserved.
    </Confirmation>
  );
}

function ProviderActions({
  provider,
  csrf,
  done,
}: {
  provider: AdminProvider;
  csrf: string;
  done: (message: string) => void;
}) {
  const verb = provider.enabled ? "Suspend" : "Resume";
  return (
    <div className="flex flex-wrap gap-2">
      {(provider.can_suspend || provider.can_resume) && (
        <Dialog
          title={verb + " provider"}
          trigger={verb}
          triggerLabel={verb + " " + provider.name}
        >
          {(close) => (
            <Confirmation
              close={close}
              reasons={
                provider.enabled ? ["provider_outage"] : ["rights_reviewed"]
              }
              submit={verb + " provider"}
              confirm={async (reason) => {
                await changeAdminProvider(provider, csrf, reason);
                done(
                  provider.enabled
                    ? "Provider suspended."
                    : "Provider resumed.",
                );
              }}
            >
              {provider.enabled
                ? "Suspend this provider and withhold its data. In-flight work must recheck permissions before storage."
                : "Resume only currently qualified, configured data. Existing permissions and cooldowns still apply."}
            </Confirmation>
          )}
        </Dialog>
      )}
      {provider.budget && (
        <Dialog
          title="Provider request limits"
          trigger="Edit limits"
          triggerLabel={"Edit limits for " + provider.name}
        >
          {(close) => (
            <QuotaForm
              provider={provider}
              csrf={csrf}
              close={close}
              done={done}
            />
          )}
        </Dialog>
      )}
    </div>
  );
}

export function AdminData({ scope, csrf }: AdminProps) {
  const [offset, setOffset] = useState(0);
  const [notice, setNotice] = useState("");
  const cache = useQueryClient();
  const query = useAdminQuery(scope, ["data", offset], (signal) =>
    readAdminData(offset, signal),
  );
  return (
    <>
      <Feedback>{notice}</Feedback>
      <Read query={query}>
        {({ providers, datasets, next_offset }) => (
          <>
            <section className="space-y-2">
              <h2 className="font-semibold">Providers</h2>
              {providers.length ? (
                <ul className="grid gap-3 sm:grid-cols-2">
                  {providers.map((provider) => {
                    const { key, name, enabled, budget } = provider;
                    return (
                      <li key={key} className={panel}>
                        <p className="font-medium">{name}</p>
                        <p className="secondary-text text-sm">
                          {enabled ? "Configured on" : "Configured off"}
                        </p>
                        <p className="text-sm">
                          {budget ? (
                            <>
                              Shared request budget {budget.minute_used}/
                              {budget.minute_limit} this minute,{" "}
                              {budget.day_used}/{budget.day_limit} today (UTC)
                            </>
                          ) : (
                            "Request budget unavailable"
                          )}
                        </p>
                        {budget?.next_at && (
                          <p className="secondary-text text-sm">
                            Next eligible <Time value={budget.next_at} />
                          </p>
                        )}
                        <ProviderActions
                          provider={provider}
                          csrf={csrf}
                          done={(message) => {
                            setNotice(message);
                            void cache.invalidateQueries({
                              queryKey: ["account", "admin", scope],
                            });
                          }}
                        />
                      </li>
                    );
                  })}
                </ul>
              ) : (
                <PageState>No providers on this page.</PageState>
              )}
            </section>
            <section className="space-y-2">
              <h2 className="font-semibold">Data capabilities</h2>
              {datasets.length ? (
                <ul className="panel divide-y divide-[var(--divider)]">
                  {datasets.map((item) => (
                    <li
                      key={item.id}
                      className="grid gap-3 p-3 text-sm md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto] md:items-start md:p-4"
                    >
                      <div className="wrap-anywhere">
                        <p className="font-medium capitalize">
                          {label(item.key)}
                        </p>
                        <p className="secondary-text">
                          {item.provider} · {item.market} ·{" "}
                          {item.mode === "fixture"
                            ? "Synthetic fixture"
                            : item.mode === "pilot"
                              ? "Qualified pilot"
                              : "Unqualified"}
                        </p>
                      </div>
                      <div>
                        <p className="capitalize">
                          {item.status === "available"
                            ? "Source checked"
                            : label(item.status)}
                        </p>
                        <p className="secondary-text">
                          Configured {item.configured ? "on" : "off"} ·{" "}
                          {item.rights_verified
                            ? "Rights verified"
                            : "Access gated"}
                        </p>
                        {item.checked_source_at && (
                          <p className="secondary-text">
                            Last validated{" "}
                            <Time value={item.checked_source_at} />
                          </p>
                        )}
                        {item.latest_observation_at && (
                          <p className="secondary-text">
                            {item.observation_kind === "quote_as_of"
                              ? "Latest retained quote as of"
                              : "Latest retained filing publication"}{" "}
                            <Time value={item.latest_observation_at} />
                          </p>
                        )}
                        {item.required_operations.length > 0 && (
                          <details className="mt-1">
                            <summary className="min-h-11 cursor-pointer py-3">
                              Required permissions
                            </summary>
                            <ul className="ml-4 list-disc">
                              {item.required_operations.map((operation) => (
                                <li key={operation}>{label(operation)}</li>
                              ))}
                            </ul>
                          </details>
                        )}
                      </div>
                      {item.can_toggle && (
                        <div>
                          <DatasetAction
                            item={item}
                            csrf={csrf}
                            done={(message) => {
                              setNotice(message);
                              void cache.invalidateQueries({
                                queryKey: ["account", "admin", scope],
                              });
                            }}
                          />
                        </div>
                      )}
                    </li>
                  ))}
                </ul>
              ) : (
                <PageState>No data capabilities on this page.</PageState>
              )}
            </section>
            <Pagination
              offset={offset}
              next={next_offset !== null}
              change={setOffset}
            />
          </>
        )}
      </Read>
    </>
  );
}

export function AdminJobs({ scope, csrf }: AdminProps) {
  const [state, setState] = useState<JobState | "">("");
  const [offset, setOffset] = useState(0);
  const [notice, setNotice] = useState("");
  const cache = useQueryClient();
  function done(message: string) {
    setNotice(message);
    void cache.invalidateQueries({ queryKey: ["account", "admin", scope] });
  }
  const query = useAdminQuery(scope, ["jobs", state, offset], (signal) =>
    readAdminJobs(state, offset, signal),
  );
  return (
    <>
      <Feedback>{notice}</Feedback>
      <div className="flex flex-wrap items-end gap-2">
        <label className="block space-y-1 text-sm font-medium">
          <span>Job status</span>
          <select
            className="field"
            value={state}
            onChange={(event) => {
              setState(
                jobStates.find((item) => item === event.target.value) ?? "",
              );
              setOffset(0);
            }}
          >
            <option value="">All statuses</option>
            {jobStates.map((item) => (
              <option value={item} key={item}>
                {label(item)}
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          className="control"
          onClick={() => void query.refetch()}
        >
          Refresh jobs
        </button>
        <Dialog title="Schedule cleanup" trigger="Schedule cleanup">
          {(close) => (
            <Confirmation
              close={close}
              reasons={["retention_cleanup"]}
              submit="Queue cleanup"
              confirm={async () => {
                const result = await scheduleAdminCleanup(csrf);
                done(
                  result.queued
                    ? "Cleanup queued for the local worker."
                    : "Cleanup is already queued or scheduled this hour.",
                );
              }}
            >
              Queue one bounded batch of confirmed account deletions, expired
              chat files and expired source metadata. The local worker processes
              the batch.
            </Confirmation>
          )}
        </Dialog>
      </div>
      <Read query={query}>
        {({ items, total }) => (
          <>
            {items.length ? (
              <ul className="panel divide-y divide-[var(--divider)]">
                {items.map((item) => (
                  <li
                    key={item.id}
                    className="grid gap-2 p-3 text-sm sm:grid-cols-[minmax(0,1fr)_9rem_auto] sm:items-center sm:p-4"
                  >
                    <div>
                      <p className="font-medium capitalize">
                        {label(item.kind)}
                      </p>
                      {item.reason && (
                        <p className="secondary-text">{item.reason}</p>
                      )}
                    </div>
                    <div>
                      <p>{label(item.state)}</p>
                      <p className="secondary-text">
                        {item.attempts}{" "}
                        {item.attempts === 1 ? "attempt" : "attempts"}
                      </p>
                    </div>
                    <div>
                      <Dialog
                        title="Job details"
                        trigger="Details"
                        triggerLabel={"Details for " + label(item.kind)}
                        drawer
                      >
                        {(close) => (
                          <>
                            <dl className="space-y-3 text-sm">
                              <div>
                                <dt className="secondary-text">Job type</dt>
                                <dd className="capitalize">
                                  {label(item.kind)}
                                </dd>
                              </div>
                              <div>
                                <dt className="secondary-text">
                                  Current status
                                </dt>
                                <dd>
                                  {label(item.state)}
                                  {item.lease_expired ? " · Lease expired" : ""}
                                </dd>
                              </div>
                              <div>
                                <dt className="secondary-text">
                                  Attempts recorded
                                </dt>
                                <dd>{item.attempts}</dd>
                              </div>
                              <div>
                                <dt className="secondary-text">
                                  Manual retries used
                                </dt>
                                <dd>{item.manual_retries} of 1</dd>
                              </div>
                              {item.next_at && (
                                <div>
                                  <dt className="secondary-text">
                                    Next scheduled attempt
                                  </dt>
                                  <dd>
                                    <Time value={item.next_at} />
                                  </dd>
                                </div>
                              )}
                              {item.reason && (
                                <div>
                                  <dt className="secondary-text">
                                    Latest recorded reason
                                  </dt>
                                  <dd>{item.reason}</dd>
                                </div>
                              )}
                            </dl>
                            {item.can_retry && (
                              <Dialog
                                title="Retry failed job"
                                trigger="Retry job"
                              >
                                {(closeConfirm) => (
                                  <Confirmation
                                    close={closeConfirm}
                                    reasons={["recovery_review"]}
                                    submit="Queue retry"
                                    confirm={async () => {
                                      const result = await retryAdminJob(
                                        item,
                                        csrf,
                                      );
                                      closeConfirm();
                                      close();
                                      done(
                                        result.queued
                                          ? "Job retry queued."
                                          : "Manual retry already used.",
                                      );
                                    }}
                                  >
                                    Queue one new bounded retry cycle. Current
                                    rights, job validity, request budgets and
                                    cooldowns still apply.
                                  </Confirmation>
                                )}
                              </Dialog>
                            )}
                            <button
                              className="control"
                              type="button"
                              onClick={close}
                            >
                              Close
                            </button>
                          </>
                        )}
                      </Dialog>
                    </div>
                  </li>
                ))}
              </ul>
            ) : (
              <PageState announcement="status">
                No jobs match this status.
              </PageState>
            )}
            <Pagination
              offset={offset}
              next={offset + pageSize < total}
              change={setOffset}
            />
          </>
        )}
      </Read>
    </>
  );
}
