"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  useInfiniteQuery,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { useEffect, useId, useRef, useState } from "react";
import { AppShell } from "@/components/app-shell";
import {
  Dialog,
  Feedback,
  Field,
  Submit,
  useAction,
} from "@/components/account/controls";
import { useAccount } from "@/components/account/provider";
import { PageState } from "@/components/page-state";
import { FileRow, FileUpload } from "@/components/library-files";
import { sizeLabel } from "@/components/ai-attachments";
import { ConfirmForm } from "@/components/watchlist-actions";
import { AccountError } from "@/lib/api/account";
import { comparisonHref } from "@/lib/comparison";
import { screenerHref } from "@/lib/screener";
import {
  kinds,
  readLibrary,
  readLibraryItem,
  removeLibraryItem,
  renameLibraryItem,
  saveNote,
  type Category,
  type LibraryItem,
  type LibraryKind,
  type Sort,
  type FileFilter,
} from "@/lib/api/library";

const labels: Record<LibraryKind, string> = {
  screener: "Screeners",
  comparison: "Comparisons",
  news: "News",
  report: "Reports",
  note: "Notes",
  response: "AI responses",
  chat: "Chats",
  file: "Files",
};
const singular: Record<LibraryKind, string> = {
  screener: "Screener",
  comparison: "Comparison",
  news: "News",
  report: "Report",
  note: "Note",
  response: "AI response",
  chat: "Chat",
  file: "File",
};
const icons: Record<LibraryKind, string> = {
  screener: "M4 6h16M4 12h16M4 18h16M8 4v4M16 10v4M10 16v4",
  comparison: "M5 7h14l-4-4m4 4-4 4M19 17H5l4-4m-4 4 4 4",
  news: "M5 3h14v18H5zM8 7h8M8 11h8M8 15h8",
  report: "M6 3h8l4 4v14H6zM14 3v5h4M9 12h6M9 16h6",
  note: "M5 3h14v18H5zM8 8h8M8 12h8M8 16h5",
  response: "m12 3 2.5 6.5 6.5 2.5-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5z",
  chat: "M4 4h16v12H9l-5 4zM8 9h8M8 12h5",
  file: "M6 3h8l4 4v14H6zM14 3v5h4",
};
const fmt = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium" });

export function ResearchLibrary() {
  const account = useAccount(true);
  if (!account.data?.account?.verified)
    return (
      <AppShell
        title="Access denied"
        restricted="Library"
        destination="/library"
      />
    );
  return (
    <AppShell title="Library" current="library" destination="/library">
      <Workspace key={account.data.session_scope ?? "guest"} />
    </AppShell>
  );
}

function Workspace() {
  const account = useAccount(true);
  const scope = account.data?.session_scope;
  const cache = useQueryClient();
  const key = ["account", "library", scope] as const;
  const [category, setCategory] = useState<Category>("all");
  const [draft, setDraft] = useState("");
  const [q, setQ] = useState("");
  const [sort, setSort] = useState<Sort>("updated");
  const [fileScope, setFileScope] = useState<FileFilter>("all");
  const [feedback, setFeedback] = useState("");
  const list = useInfiniteQuery({
    queryKey: [...key, category, q, sort, fileScope],
    queryFn: ({ pageParam, signal }) =>
      readLibrary(category, q, sort, pageParam, signal, fileScope),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
    enabled: Boolean(scope && account.data?.fixtures),
    gcTime: 0,
    refetchInterval: 30_000,
  });
  const first = list.data?.pages[0];
  const rows = list.isSuccess
    ? list.data.pages.flatMap((page) => page.items)
    : [];
  async function change(
    work: (csrf: string) => Promise<unknown>,
    message: string,
  ) {
    if (!scope || !account.data?.csrf)
      throw new AccountError("Sign in to continue.", "sign_in_required");
    try {
      await work(account.data.csrf);
      await cache.invalidateQueries({ queryKey: ["account", "ai", scope] });
      await cache.invalidateQueries({ queryKey: key });
      setFeedback(message);
    } catch (error) {
      if (
        error instanceof AccountError &&
        ["sign_in_required", "verify_required"].includes(error.code)
      ) {
        await cache.cancelQueries({ queryKey: key });
        cache.removeQueries({ queryKey: key });
        await account.refresh();
      }
      throw error;
    }
  }
  function clearSearch() {
    setDraft("");
    setQ("");
  }
  if (!account.data?.fixtures)
    return <PageState>Research Library is unavailable.</PageState>;
  return (
    <div className="max-w-5xl min-w-0 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="secondary-text text-sm max-w-xl">
          {category === "file"
            ? "Manage reusable files and chat attachments."
            : "Your saved research, notes and conversations."}
        </p>
        {category === "file" ? (
          <FileUpload enabled={Boolean(first?.files_enabled)} change={change} />
        ) : (
          <Dialog title="New research note" trigger="New note" primary>
            {(close) => (
              <NoteForm
                close={close}
                submit={(title, content) =>
                  change(
                    (csrf) => saveNote(csrf, title, content),
                    "Note saved.",
                  )
                }
              />
            )}
          </Dialog>
        )}
      </div>
      {category === "file" && first && (
        <section
          aria-label="Storage usage"
          className="panel p-3 sm:p-4 space-y-2"
        >
          <div className="flex flex-wrap justify-between gap-2 text-sm">
            <span>
              {sizeLabel(first.storage.used_bytes)} of{" "}
              {sizeLabel(first.storage.account_bytes)} used
            </span>
            <span>
              {first.storage.used_files} of {first.storage.account_files} files
            </span>
          </div>
          <progress
            className="w-full h-2 accent-[var(--brand)]"
            aria-label="Account storage used"
            value={first.storage.used_bytes}
            max={first.storage.account_bytes}
          />
          <p className="secondary-text text-xs">
            3 MiB per file · Synthetic examples only
          </p>
          {!first.files_enabled && (
            <p className="secondary-text text-sm">
              File upload, preview and AI processing are unavailable. Existing
              files can be managed or deleted.
            </p>
          )}
        </section>
      )}
      <form
        className="flex flex-wrap gap-2 items-end"
        onSubmit={(event) => {
          event.preventDefault();
          setQ(draft.trim());
        }}
      >
        <div className="flex-1 min-w-[12rem] space-y-1">
          <label className="block text-sm font-medium" htmlFor="library-search">
            {category === "file" ? "Search files" : "Search saved research"}
          </label>
          <div className="flex gap-2">
            <input
              id="library-search"
              type="search"
              className="field"
              maxLength={100}
              placeholder={
                category === "file" ? "Search files" : "Search saved research"
              }
              value={draft}
              onChange={(event) => {
                setDraft(event.target.value);
                if (!event.target.value) setQ("");
              }}
            />
            <button type="submit" className="control">
              Search
            </button>
          </div>
        </div>
        <label className="space-y-1 text-sm font-medium w-full sm:w-auto">
          Sort by
          <select
            className="field"
            value={sort}
            onChange={(event) => {
              const value = event.target.value;
              if (
                value === "updated" ||
                value === "saved" ||
                value === "title" ||
                value === "size"
              )
                setSort(value);
            }}
          >
            <option value="updated">Recently updated</option>
            <option value="saved">Newest saved</option>
            <option value="title">Title A–Z</option>
            {category === "file" && <option value="size">Largest size</option>}
          </select>
        </label>
      </form>
      <div
        className="flex gap-2 overflow-x-auto py-1"
        role="group"
        aria-label="Library categories"
      >
        {(["all", ...kinds] as const).map((kind) => (
          <button
            type="button"
            key={kind}
            aria-pressed={category === kind}
            data-variant={category === kind ? "primary" : undefined}
            className="control shrink-0"
            onClick={(event) => {
              setCategory(kind);
              if (kind !== "file" && sort === "size") setSort("updated");
              event.currentTarget.scrollIntoView({
                block: "nearest",
                inline: "nearest",
              });
            }}
          >
            {kind === "all" ? "All" : labels[kind]}
            {first &&
              ` (${kind === "all" ? first.all_count : first.counts[kind]})`}
          </button>
        ))}
      </div>
      {category === "file" && (
        <div
          role="group"
          aria-label="File scope"
          className="flex flex-wrap gap-2"
        >
          {(
            [
              ["all", "All files"],
              ["library", "Saved to Library"],
              ["chat", "Chat-only files"],
            ] as const
          ).map(([value, label]) => (
            <button
              key={value}
              className="control"
              aria-pressed={fileScope === value}
              data-variant={fileScope === value ? "primary" : undefined}
              onClick={() => setFileScope(value)}
            >
              {label}
              {first && ` (${first.file_counts[value]})`}
            </button>
          ))}
        </div>
      )}
      <Feedback>{feedback}</Feedback>
      {list.isPending ? (
        <div
          role="status"
          className="panel divide-y divide-[var(--divider)]"
          aria-live="polite"
        >
          <span className="sr-only">Loading saved research…</span>
          {[1, 2, 3].map((n) => (
            <div key={n} className="p-4 space-y-2" aria-hidden="true">
              <div className="h-4 w-1/2 rounded bg-[var(--neutral-hover)]" />
              <div className="h-3 w-2/3 rounded bg-[var(--neutral-hover)]" />
            </div>
          ))}
        </div>
      ) : list.isError ? (
        <PageState
          announcement="alert"
          action={
            <button className="control" onClick={() => void list.refetch()}>
              Retry
            </button>
          }
        >
          Could not load your saved research. Try again.
        </PageState>
      ) : !rows.length ? (
        <PageState
          action={
            q ? (
              <button className="control" onClick={clearSearch}>
                Clear search
              </button>
            ) : category === "comparison" ? (
              <Link href="/compare" className="control">
                Open Compare
              </Link>
            ) : undefined
          }
        >
          {q
            ? `No saved research matches “${q}”.`
            : category === "all"
              ? "Save screeners, reports, news or AI responses, or write a research note to get started."
              : `No saved ${labels[category].toLowerCase()} yet.`}
        </PageState>
      ) : (
        <>
          <ul
            className="panel divide-y divide-[var(--divider)]"
            aria-label="Saved research"
          >
            {rows.map((row) => (
              <li key={`${row.kind}:${row.id}`}>
                {row.file ? (
                  <FileRow file={row.file} change={change} />
                ) : (
                  <LibraryRow row={row} change={change} />
                )}
              </li>
            ))}
          </ul>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p role="status" className="secondary-text text-sm">
              Showing {rows.length} of {first?.total ?? rows.length} items
            </p>
            {list.hasNextPage && (
              <button
                className="control"
                onClick={() => void list.fetchNextPage()}
                disabled={list.isFetchingNextPage}
              >
                {list.isFetchingNextPage ? "Loading…" : "Load more"}
              </button>
            )}
          </div>
        </>
      )}
      {category === "file" && (
        <p className="secondary-text text-xs">
          Unused drafts expire after 24 hours · Chat-only files expire seven
          days after last use · Saved Library files remain until deletion.
        </p>
      )}
    </div>
  );
}

type Change = (
  work: (csrf: string) => Promise<unknown>,
  message: string,
) => Promise<void>;

function LibraryRow({ row, change }: { row: LibraryItem; change: Change }) {
  const router = useRouter();
  const action = useAction();
  const isSource = row.kind === "news" || row.kind === "report";
  const update =
    row.kind === "chat" ||
    row.kind === "note" ||
    row.updated_at !== row.saved_at;
  const title =
    row.kind === "chat"
      ? "Delete conversation"
      : row.kind === "note"
        ? "Delete note"
        : row.kind === "response"
          ? "Remove saved response"
          : "Remove saved item";
  const description =
    row.kind === "chat"
      ? "This permanently deletes the conversation, its messages and saved responses."
      : row.kind === "note"
        ? "This permanently deletes your research note."
        : row.kind === "response"
          ? "This removes the saved response from your Library. The original message remains in its conversation."
          : "Remove this item from your saved research?";
  async function open() {
    const current = await readLibraryItem(row);
    if (!current.available)
      throw new AccountError(
        "This saved item is unavailable. Refresh the Library or remove it.",
        "unavailable",
      );
    if (current.screen) router.push(screenerHref(current.screen));
    else if (current.comparison)
      router.push(
        comparisonHref(
          current.comparison.listings[0]!.market,
          current.comparison.listings,
          current.comparison.performance,
          current.comparison.metrics,
        ),
      );
    else if (current.conversation_id)
      router.push(
        `/ai?${new URLSearchParams({ conversation: current.conversation_id, ...(current.response_id ? { response: current.response_id } : {}) })}`,
      );
  }
  return (
    <article className="p-3 sm:p-4 min-w-0 flex flex-wrap items-start gap-3">
      <span
        className="rounded-lg p-2 bg-[var(--neutral-hover)] text-[var(--brand)]"
        aria-hidden="true"
      >
        <svg
          width="24"
          height="24"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.6"
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <path d={icons[row.kind]} />
        </svg>
      </span>
      <div className="min-w-0 flex-1 space-y-1">
        <h2 className="font-semibold text-base leading-6 wrap-anywhere">
          {row.title}
        </h2>
        <p className="secondary-text text-sm wrap-anywhere">
          {[
            singular[row.kind],
            ...row.markets,
            ...(row.mode === "synthetic" ? ["Synthetic example"] : []),
            ...row.metadata,
            `${update ? "Updated" : "Saved"} ${fmt.format(new Date((update ? row.updated_at : row.saved_at)!))}`,
          ].join(" · ")}
        </p>
        {!row.available && (
          <p className="text-[var(--warning)] text-sm">
            Source or saved research unavailable.
          </p>
        )}
        <Feedback error>{action.error}</Feedback>
      </div>
      <div className="basis-full sm:basis-auto flex flex-wrap gap-2 sm:justify-end items-start">
        {row.available &&
          (row.kind === "note" ? (
            <Dialog
              title="Edit research note"
              trigger="Edit"
              triggerLabel={`Edit ${row.title}`}
            >
              {(close) => (
                <NoteForm
                  row={row}
                  close={close}
                  submit={(title, content) =>
                    change(
                      (csrf) => saveNote(csrf, title, content, row.id),
                      "Note updated.",
                    )
                  }
                />
              )}
            </Dialog>
          ) : isSource ? (
            <Dialog
              title="Saved source"
              trigger={row.source_url ? "Open original" : "View details"}
              triggerLabel={`${row.source_url ? "Open original" : "View details"} ${row.title}`}
            >
              {(close) => (
                <>
                  <SourceDetails row={row} />
                  <button className="control" onClick={close}>
                    Close
                  </button>
                </>
              )}
            </Dialog>
          ) : (
            <button
              className="control"
              disabled={action.busy}
              onClick={() => void action.run(open)}
              aria-label={`${row.kind === "chat" ? "Resume" : row.kind === "response" ? "Open in chat" : "Open"} ${row.title}`}
            >
              {row.kind === "chat"
                ? "Resume"
                : row.kind === "response"
                  ? "Open in chat"
                  : "Open"}
            </button>
          ))}
        <div className="[&>button]:min-w-11">
          <Dialog
            title="Saved item actions"
            trigger="···"
            triggerLabel={`Actions for ${row.title}`}
          >
            {(close) => (
              <ItemActions
                row={row}
                change={change}
                close={close}
                title={title}
                description={description}
                canRename={row.available && !isSource && row.kind !== "note"}
              />
            )}
          </Dialog>
        </div>
      </div>
    </article>
  );
}

function ItemActions({
  row,
  change,
  close,
  title,
  description,
  canRename,
}: {
  row: LibraryItem;
  change: Change;
  close: () => void;
  title: string;
  description: string;
  canRename: boolean;
}) {
  const [view, setView] = useState<"actions" | "rename" | "remove">("actions");
  const subheading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    if (view !== "actions") subheading.current?.focus();
  }, [view]);
  if (view === "rename")
    return (
      <>
        <h3 className="font-medium" ref={subheading} tabIndex={-1}>
          Rename saved item
        </h3>
        <RenameForm
          row={row}
          close={close}
          submit={(title) =>
            change(
              (csrf) => renameLibraryItem(csrf, row, title),
              "Name updated.",
            )
          }
        />
      </>
    );
  if (view === "remove")
    return (
      <>
        <h3 className="font-medium" ref={subheading} tabIndex={-1}>
          {title}?
        </h3>
        <ConfirmForm
          description={description}
          actionLabel={
            row.kind === "chat" || row.kind === "note"
              ? "Delete permanently"
              : "Remove from Library"
          }
          close={close}
          confirm={async () => {
            await change(
              (csrf) => removeLibraryItem(csrf, row),
              "Item removed.",
            );
            requestAnimationFrame(() =>
              document.getElementById("library-search")?.focus(),
            );
          }}
        />
      </>
    );
  return (
    <div className="space-y-3">
      <p className="text-sm wrap-anywhere">{row.title}</p>
      <div className="flex flex-wrap gap-2">
        {canRename && (
          <button className="control" onClick={() => setView("rename")}>
            Rename
          </button>
        )}
        <button className="control" onClick={() => setView("remove")}>
          {title}
        </button>
        <button className="control" onClick={close}>
          Close
        </button>
      </div>
    </div>
  );
}

function NoteForm({
  row,
  close,
  submit,
}: {
  row?: LibraryItem;
  close: () => void;
  submit: (title: string, content: string) => Promise<void>;
}) {
  const [title, setTitle] = useState(row?.title ?? "");
  const [content, setContent] = useState(row?.content ?? "");
  const action = useAction();
  const id = useId();
  return (
    <form
      className="space-y-3"
      onSubmit={(event) => {
        event.preventDefault();
        void action.run(async () => {
          await submit(title.trim(), content);
          close();
        });
      }}
    >
      <Field
        label="Title"
        maxLength={120}
        required
        value={title}
        onChange={(event) => setTitle(event.target.value)}
      />
      <label className="block text-sm font-medium" htmlFor={id}>
        Note content
      </label>
      <textarea
        className="field min-h-32"
        id={id}
        maxLength={4000}
        value={content}
        onChange={(event) => setContent(event.target.value)}
      />
      <p className="secondary-text text-xs">
        {content.length} / 4000 characters · Plain text
      </p>
      <Feedback error>{action.error}</Feedback>
      <div className="flex flex-wrap justify-end gap-2">
        <button type="button" className="control" onClick={close}>
          Cancel
        </button>
        <Submit busy={action.busy} disabled={!title.trim()}>
          Save
        </Submit>
      </div>
    </form>
  );
}

function RenameForm({
  row,
  submit,
  close,
}: {
  row: LibraryItem;
  submit: (title: string) => Promise<void>;
  close: () => void;
}) {
  const [title, setTitle] = useState(row.title);
  const action = useAction();
  return (
    <form
      className="space-y-3"
      onSubmit={(event) => {
        event.preventDefault();
        void action.run(async () => {
          await submit(title.trim());
          close();
        });
      }}
    >
      <Field
        label="Title"
        value={title}
        maxLength={
          row.kind === "chat" ? 100 : row.kind === "response" ? 120 : 80
        }
        required
        onChange={(event) => setTitle(event.target.value)}
      />
      <Feedback error>{action.error}</Feedback>
      <div className="flex gap-2 justify-end">
        <button type="button" className="control" onClick={close}>
          Cancel
        </button>
        <Submit busy={action.busy} disabled={!title.trim()}>
          Save
        </Submit>
      </div>
    </form>
  );
}

function SourceDetails({ row }: { row: LibraryItem }) {
  const scope = useAccount(true).data?.session_scope;
  const query = useQuery({
    queryKey: ["account", "library", scope, "source", row.kind, row.id],
    queryFn: ({ signal }) => readLibraryItem(row, signal),
    gcTime: 0,
    staleTime: 0,
  });
  if (query.isPending || query.isFetching)
    return <p role="status">Checking source permissions…</p>;
  if (query.isError || !query.data?.available)
    return (
      <Feedback error>
        Source unavailable. Remove the saved reference or check again later.
      </Feedback>
    );
  const source = query.data;
  return (
    <div className="space-y-3">
      <h3 className="font-semibold wrap-anywhere">{source.title}</h3>
      <p className="secondary-text text-sm">
        {source.mode === "synthetic" ? "Synthetic example · " : ""}
        {source.metadata.join(" · ")}
      </p>
      {source.source_url && (
        <a
          className="control"
          href={source.source_url}
          target="_blank"
          rel="noopener noreferrer"
        >
          Open original (new tab)
        </a>
      )}
    </div>
  );
}
