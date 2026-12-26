"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  useInfiniteQuery,
  useQuery,
  useQueryClient,
  type InfiniteData,
} from "@tanstack/react-query";
import { AppShell } from "@/components/app-shell";
import {
  Dialog,
  Feedback,
  Field,
  Submit,
  useAction,
} from "@/components/account/controls";
import { useAccount } from "@/components/account/provider";
import { ResponseActions, ResponseEvidence } from "@/components/ai-response";
import {
  DraftAttachments,
  LibraryFilePicker,
  SentAttachment,
  defaultSelection,
  type DraftFile,
} from "@/components/ai-attachments";
import {
  cancelRun,
  createConversation,
  deleteConversation,
  deleteAttachment,
  editMessage,
  exportAiResponse,
  saveAiResponse,
  resolveResearchContext,
  isActive,
  readAiStatus,
  readAttachment,
  readConversations,
  readHistory,
  regenerateMessage,
  renameConversation,
  sendMessage,
  streamRun,
  uploadAttachment,
  type AiContext,
  type Attachment,
  type AiHistory,
  type AiMessage,
  type AiRun,
  type AiStatus,
  type AskInput,
  type Conversation,
  type HistoryCursor,
  type ResearchLabel,
  type ResearchReference,
  type Suggestion,
} from "@/lib/api/ai";
import { AccountError } from "@/lib/api/account";
import { companyHref } from "@/lib/company-research";
import {
  clearAiFileHandoff,
  clearAiHandoff,
  readAiFileHandoff,
  readAiHandoff,
} from "@/lib/ai-handoff";
import {
  screenSpec,
  screenerHref,
  shiftDecimal,
  type ScreenSpec,
} from "@/lib/screener";

const starters = [
  "What is the difference between revenue and profit?",
  "How do I understand a company's financial statements?",
  "What is compound interest?",
  "What does the P/E ratio measure?",
];

export function AiWorkspace({
  initialConversation,
  initialResponse,
}: { initialConversation?: string; initialResponse?: string } = {}) {
  const account = useAccount(true);
  if (!account.data?.account?.verified)
    return (
      <AppShell
        title="Access denied"
        restricted="FinFetch AI"
        destination="/ai"
      />
    );
  return (
    <AppShell title="FinFetch AI" current="ai" destination="/ai">
      <ConversationWorkspace
        key={`${account.data.session_scope ?? "guest"}:${initialConversation ?? ""}:${initialResponse ?? ""}`}
        initialConversation={initialConversation}
        initialResponse={initialResponse}
      />
    </AppShell>
  );
}

function ConversationWorkspace({
  initialConversation,
  initialResponse,
}: {
  initialConversation?: string;
  initialResponse?: string;
}) {
  const account = useAccount(true);
  const scope = account.data?.session_scope;
  const cache = useQueryClient();
  const key = ["account", "ai", scope] as const;
  const statusKey = [...key, "status"] as const;
  const historyKey = [...key, "history"] as const;
  const [selection, setSelected] = useState<string | null>(
    initialConversation ?? (readAiFileHandoff(scope) ? "" : null),
  );
  const [savedHead, setSavedHead] = useState<string | null>(
    initialResponse ?? null,
  );
  const [handoff, setHandoff] = useState(() =>
    initialConversation ? null : readAiHandoff(scope),
  );
  const [draft, setDraft] = useState(() =>
    initialConversation ? "" : (readAiHandoff(scope)?.question ?? ""),
  );
  const [research, setResearch] = useState<ResearchReference | null>(() =>
    initialConversation ? null : (readAiHandoff(scope)?.context ?? null),
  );
  const [contextMarket, setContextMarket] = useState<"US" | "IN" | null>(null);
  const [collapsed, setCollapsed] = useState(false);
  const [connectionError, setConnectionError] = useState("");
  const [reconnect, setReconnect] = useState(0);
  const [announcement, setAnnouncement] = useState("");
  const [files, setFiles] = useState<DraftFile[]>([]);
  const [pendingFile, setPendingFile] = useState(() =>
    readAiFileHandoff(scope),
  );
  const [uploading, setUploading] = useState(false);
  const filePicker = useRef<HTMLInputElement>(null);
  const composer = useRef<HTMLTextAreaElement>(null);
  const attempt = useRef<{ signature: string; key: string } | null>(null);
  const action = useAction();
  const stop = useAction();
  const status = useQuery({
    queryKey: statusKey,
    queryFn: ({ signal }) => readAiStatus(signal),
    enabled: Boolean(scope),
    gcTime: 0,
    refetchInterval: (query) =>
      isActive(query.state.data?.active_run) ? 900 : 30_000,
  });
  const lists = useQuery({
    queryKey: [...key, "lists"],
    queryFn: ({ signal }) => readConversations(signal),
    enabled: Boolean(scope),
    gcTime: 0,
  });
  const activeRun = status.data?.active_run;
  const activeId = isActive(activeRun) ? activeRun.id : null;
  const selected = selection ?? activeRun?.conversation_id ?? "";
  const current = lists.data?.find((row) => row.id === selected);
  const detail = useInfiniteQuery({
    queryKey: [...historyKey, selected, savedHead],
    queryFn: ({ pageParam, signal }) =>
      readHistory(selected, pageParam, signal, savedHead),
    initialPageParam: null as HistoryCursor | null,
    getNextPageParam: (last) =>
      last.next_before && last.branch
        ? { before: last.next_before, branch: last.branch }
        : undefined,
    enabled: Boolean(scope && selected),
    gcTime: 0,
    refetchInterval: (query) =>
      query.state.data?.pages.some((page) =>
        page.messages.some(
          (message) =>
            message.attachments.length > 0 ||
            Boolean(message.run?.presentation),
        ),
      )
        ? 30_000
        : false,
  });
  const rows =
    detail.data?.pages
      .slice()
      .reverse()
      .flatMap((page) => page.messages) ?? [];
  const contexts = status.data?.contexts ?? [];
  const context = contexts.find((row) => row.market === contextMarket);
  const enabled = status.data?.mode === "fixture";
  const busy = Boolean(
    activeId || action.busy || action.seconds > 0 || uploading,
  );
  const filesEnabled = Boolean(status.data?.attachments);
  const limits = status.data?.attachment_limits;
  const totalPages = files.reduce(
    (total, item) =>
      total +
      (item.selection?.page_from && item.selection.page_to
        ? item.selection.page_to - item.selection.page_from + 1
        : 0),
    0,
  );
  const filesBlocked =
    files.some((item) => !item.selection || item.error) ||
    totalPages > (limits?.max_pdf_pages ?? 20) ||
    (files.length > 0 && !filesEnabled);
  const statusTitle = enabled
    ? "Educational & synthetic preview"
    : "AI unavailable";

  useEffect(() => {
    if (handoff) clearAiHandoff();
  }, [handoff]);
  useEffect(() => {
    if (pendingFile) clearAiFileHandoff();
  }, [pendingFile]);

  useEffect(() => {
    if (!activeId || !scope) return;
    const controller = new AbortController();
    const queryKey = ["account", "ai", scope, "status"];
    const histories = ["account", "ai", scope, "history"];
    void streamRun(activeId, controller.signal, (value) => {
      setSelected((prior) => prior ?? value.conversation_id);
      setConnectionError("");
      cache.setQueryData<AiStatus>(queryKey, (prior) => {
        if (!prior || (prior.active_run && prior.active_run.id !== value.id))
          return prior;
        if (prior.active_run && prior.active_run.revision > value.revision)
          return prior;
        return { ...prior, active_run: isActive(value) ? value : null };
      });
      if (!isActive(value)) {
        setAnnouncement(
          value.state === "completed"
            ? "Response ready."
            : value.state === "cancelled"
              ? "Generation stopped."
              : "Response interrupted.",
        );
        void cache.invalidateQueries({ queryKey: histories });
      }
    })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        setConnectionError(
          "Connection interrupted. Reconnect to check the saved response.",
        );
        if (error instanceof AccountError && error.code === "sign_in_required")
          void cache.invalidateQueries({ queryKey: ["account", "context"] });
      })
      .finally(() => {
        void cache.invalidateQueries({ queryKey });
        void cache.invalidateQueries({ queryKey: histories });
      });
    return () => {
      controller.abort();
      void cache.invalidateQueries({ queryKey: histories });
    };
  }, [activeId, cache, scope, reconnect]);

  async function mutate<T>(work: (csrf: string) => Promise<T>) {
    if (!account.data?.csrf)
      throw new AccountError("Sign in to continue.", "sign_in_required");
    try {
      return await work(account.data.csrf);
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

  async function refresh() {
    await cache.invalidateQueries({ queryKey: key });
    await cache.invalidateQueries({ queryKey: ["account", "library", scope] });
  }

  function newChat() {
    setSelected("");
    setSavedHead(null);
    setDraft("");
    setContextMarket(null);
    setResearch(null);
    setHandoff(null);
    setFiles([]);
    setPendingFile(null);
    setAnnouncement("New conversation.");
    action.setError("");
    composer.current?.focus();
  }

  function select(id: string) {
    setSelected(id);
    setSavedHead(null);
    setDraft("");
    setContextMarket(null);
    setResearch(null);
    setHandoff(null);
    setFiles([]);
    setPendingFile(null);
    action.setError("");
  }

  async function begin(
    work: (csrf: string, requestKey: string) => Promise<AiRun>,
    signature: string,
  ) {
    if (attempt.current?.signature !== signature)
      attempt.current = { signature, key: crypto.randomUUID() };
    const value = await mutate((csrf) => work(csrf, attempt.current!.key));
    attempt.current = null;
    cache.setQueryData<AiStatus>(statusKey, (prior) =>
      prior ? { ...prior, active_run: isActive(value) ? value : null } : prior,
    );
    setConnectionError("");
    await cache.invalidateQueries({ queryKey: [...key, "lists"] });
    await cache.invalidateQueries({
      queryKey: [...historyKey, value.conversation_id],
    });
  }

  async function attach(chosen: File[]) {
    if (!filesEnabled || !limits || busy || !chosen.length) return;
    if (files.length + chosen.length > limits.max_files) {
      action.setError(`Choose up to ${limits.max_files} files per message.`);
      return;
    }
    setUploading(true);
    action.setError("");
    try {
      const id = selected || (await mutate(createConversation)).id;
      setSelected(id);
      await cache.invalidateQueries({ queryKey: [...key, "lists"] });
      for (const file of chosen) {
        const draftKey = crypto.randomUUID();
        setFiles((prior) => [...prior, { key: draftKey, name: file.name }]);
        try {
          if (file.size > limits.max_file_bytes || file.size === 0)
            throw new Error("Choose a non-empty file up to 3 MiB.");
          const value = await mutate((csrf) =>
            uploadAttachment(csrf, id, file),
          );
          setFiles((prior) =>
            prior.map((item) =>
              item.key === draftKey
                ? {
                    ...item,
                    file: value,
                    selection: defaultSelection(value, limits),
                  }
                : item,
            ),
          );
        } catch (error) {
          setFiles((prior) =>
            prior.map((item) =>
              item.key === draftKey
                ? {
                    ...item,
                    error:
                      error instanceof Error
                        ? error.message
                        : "File could not be checked.",
                  }
                : item,
            ),
          );
        }
      }
    } catch {
      action.setError(
        "Could not start a conversation for these files. Try again.",
      );
    } finally {
      setUploading(false);
    }
  }

  async function attachLibrary(chosen: Attachment[]) {
    if (!filesEnabled || !limits || busy || !chosen.length) return;
    await action.run(async () => {
      const rechecked = await Promise.all(
        chosen.map((file) => readAttachment(file.id)),
      );
      const existing = new Set(files.map((row) => row.file?.id));
      const added = rechecked.filter((file) => !existing.has(file.id));
      const bytes = [...files.map((row) => row.file), ...added].reduce(
        (sum, file) => sum + (file?.size_bytes ?? 0),
        0,
      );
      if (
        added.some(
          (file) => file.scope !== "library" || file.state !== "ready",
        ) ||
        files.length + added.length > limits.max_files ||
        bytes > limits.max_total_bytes
      )
        throw new Error(
          "Choose eligible Library files within the message limits.",
        );
      setFiles((prior) => [
        ...prior,
        ...added.map((file) => ({
          key: file.id,
          name: file.label || file.filename || "Library file",
          file,
          selection: defaultSelection(file, limits),
        })),
      ]);
      setPendingFile(null);
      composer.current?.focus();
    });
  }

  async function removeFile(id: string, draftOnly = false) {
    try {
      await mutate((csrf) => deleteAttachment(csrf, id, draftOnly));
    } catch (error) {
      if (
        draftOnly &&
        error instanceof AccountError &&
        error.code === "file_saved"
      ) {
        setFiles((prior) => prior.filter((item) => item.file?.id !== id));
        await refresh();
        return;
      }
      throw error;
    }
    setFiles((prior) => prior.filter((item) => item.file?.id !== id));
    // Clear stale file-backed evidence from all conversation pages immediately.
    // Reload the authoritative redacted history after the mutation.
    cache.setQueriesData<InfiniteData<AiHistory>>(
      { queryKey: historyKey },
      (prior) => {
        if (!prior) return prior;
        const affected = new Set(
          prior.pages.flatMap((page) =>
            page.messages
              .filter((message) =>
                message.attachments.some((file) => file.id === id),
              )
              .map((message) => message.id),
          ),
        );
        return {
          ...prior,
          pages: prior.pages.map((page) => ({
            ...page,
            messages: page.messages.map((message) => {
              if (affected.has(message.id))
                return {
                  ...message,
                  attachments: message.attachments.map((file) =>
                    file.id === id
                      ? {
                          id,
                          state: "unavailable",
                          filename: null,
                          format: null,
                          details: null,
                          size_bytes: null,
                          expires_at: null,
                          selection: null,
                        }
                      : file,
                  ),
                };
              if (message.run && affected.has(message.run.prompt_id)) {
                const content =
                  "File expired, deleted or unavailable. Re-attach a file to ask again.";
                return {
                  ...message,
                  content,
                  run: {
                    ...message.run,
                    content,
                    presentation: null,
                    suggestions: [],
                    can_export: false,
                    can_save: false,
                  },
                };
              }
              return message;
            }),
          })),
        };
      },
    );
    await refresh();
  }

  function removeDraft(item: DraftFile) {
    if (item.file && item.file.scope !== "library") {
      void action.run(() => removeFile(item.file!.id, true));
    } else {
      setFiles((prior) => prior.filter((row) => row.key !== item.key));
    }
  }

  function submit() {
    if (!enabled || busy || savedHead || filesBlocked || !draft.trim()) return;
    void action.run(async () => {
      const body: AskInput = {
        content: draft.trim(),
        context_market: research ? null : contextMarket,
        ...(research ? { research_context: research } : {}),
        ...(files.length
          ? {
              attachments: files.flatMap((item) =>
                item.selection ? [item.selection] : [],
              ),
            }
          : {}),
      };
      const id = selected || (await mutate(createConversation)).id;
      setSelected(id);
      await begin(
        (csrf, requestKey) => sendMessage(csrf, id, body, requestKey),
        JSON.stringify([id, body]),
      );
      setDraft("");
      setFiles([]);
    });
  }

  async function edit(row: AiMessage, content: string) {
    const body: AskInput = {
      content,
      context_market: row.context?.market ?? null,
      ...(row.research_context
        ? { research_context: row.research_context }
        : {}),
      ...(row.attachments.length
        ? {
            attachments: row.attachments.flatMap((file) =>
              file.selection ? [file.selection] : [],
            ),
          }
        : {}),
    };
    await begin(
      (csrf, requestKey) =>
        editMessage(csrf, selected, row.id, body, requestKey),
      JSON.stringify([selected, row.id, body]),
    );
  }

  function regenerate(row: AiMessage) {
    void action.run(() =>
      begin(
        (csrf, requestKey) =>
          regenerateMessage(csrf, selected, row.id, requestKey),
        JSON.stringify([selected, row.id, "regenerate"]),
      ),
    );
  }

  function cancel() {
    if (!activeId) return;
    void stop.run(async () => {
      await mutate((csrf) => cancelRun(csrf, activeId));
      setConnectionError("");
      setAnnouncement("Generation stopped.");
      await refresh();
    });
  }

  const historyPanel = (close?: () => void) => (
    <div className="space-y-4">
      <button
        className="control w-full"
        data-variant="primary"
        type="button"
        disabled={!enabled || action.busy || uploading}
        onClick={() => {
          newChat();
          close?.();
        }}
      >
        + New chat
      </button>
      <p className="secondary-text text-sm font-semibold">
        Recent conversations
      </p>
      {lists.isPending ? (
        <p role="status" className="secondary-text text-sm">
          Loading conversations…
        </p>
      ) : lists.isError ? (
        <button className="control" onClick={() => void lists.refetch()}>
          Retry history
        </button>
      ) : lists.data?.length ? (
        <ul className="space-y-1">
          {lists.data.map((row) => (
            <li key={row.id}>
              <button
                type="button"
                aria-current={row.id === selected ? "true" : undefined}
                className="ai-history-item rounded-lg w-full px-3 py-2 text-start text-sm min-h-11 wrap-anywhere"
                disabled={action.busy || uploading}
                onClick={() => {
                  select(row.id);
                  close?.();
                }}
              >
                <span className="block font-medium">{row.title}</span>
                <span className="secondary-text text-xs">
                  {new Date(row.updated_at).toLocaleDateString()}
                </span>
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="secondary-text text-sm">
          No conversations yet. Start a new chat or choose a starter question.
        </p>
      )}
    </div>
  );

  return (
    <div className="panel min-w-0 overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b shell-divider p-3 lg:hidden">
        <Dialog title="Conversation history" trigger="History" drawer>
          {(close) => (
            <>
              {historyPanel(close)}
              <button type="button" className="control" onClick={close}>
                Close
              </button>
            </>
          )}
        </Dialog>
        <button
          type="button"
          className="control"
          data-variant="primary"
          disabled={!enabled || action.busy || uploading}
          onClick={newChat}
        >
          + New chat
        </button>
      </div>
      <div
        className={`grid min-w-0 ${collapsed ? "lg:grid-cols-[auto_minmax(0,1fr)]" : "lg:grid-cols-[minmax(13rem,16rem)_minmax(0,1fr)]"}`}
      >
        <aside
          aria-label="Conversation history"
          className="hidden min-w-0 border-e shell-divider p-4 lg:block"
        >
          <button
            type="button"
            className="control mb-3 w-full"
            onClick={() => setCollapsed(!collapsed)}
          >
            {collapsed ? "Show history" : "Hide history"}
          </button>
          {!collapsed && historyPanel()}
        </aside>
        <section
          aria-label="AI conversation"
          className="flex min-w-0 flex-col gap-3 p-3 sm:gap-5 sm:p-5 lg:p-6 sm:min-h-[min(40rem,75dvh)]"
        >
          <header className="flex flex-wrap items-start justify-between gap-2">
            <div className="min-w-0">
              <h2
                className={`wrap-anywhere ${current ? "" : "hidden sm:block"}`}
              >
                {current?.title ??
                  (research ? handoff?.label.label : null) ??
                  "New conversation"}
              </h2>
              <p className="secondary-text text-sm">{statusTitle}</p>
            </div>
            {current && (
              <ConversationActions
                row={current}
                disabled={action.busy || uploading}
                rename={async (title) => {
                  await mutate((csrf) =>
                    renameConversation(csrf, current.id, title),
                  );
                  await refresh();
                }}
                remove={async () => {
                  await mutate((csrf) => deleteConversation(csrf, current.id));
                  newChat();
                  await refresh();
                }}
              />
            )}
          </header>
          {status.isError && (
            <Feedback error>
              Could not check AI availability.{" "}
              <button className="control" onClick={() => void status.refetch()}>
                Retry
              </button>
            </Feedback>
          )}
          {status.isPending && (
            <p role="status" className="secondary-text text-sm">
              Checking AI availability…
            </p>
          )}
          {status.data?.mode === "off" && (
            <Feedback>
              AI is currently unavailable. Your conversation history remains
              readable.
            </Feedback>
          )}
          <Feedback error>{action.error}</Feedback>
          {action.seconds > 0 && (
            <p className="secondary-text text-sm">
              Try again in {action.seconds}s.
            </p>
          )}
          <Feedback error>{stop.error}</Feedback>
          {connectionError && activeId && (
            <Feedback error>
              {connectionError}{" "}
              <button
                type="button"
                className="control"
                onClick={() => {
                  setConnectionError("");
                  setReconnect((n) => n + 1);
                }}
              >
                Reconnect
              </button>
            </Feedback>
          )}
          <p role="status" className="sr-only">
            {announcement}
          </p>
          {selected && detail.isError ? (
            <Feedback error>
              Could not load conversation.{" "}
              <button className="control" onClick={() => void detail.refetch()}>
                Retry
              </button>
            </Feedback>
          ) : selected && detail.isPending ? (
            <p role="status">Loading conversation…</p>
          ) : rows.length ? (
            <div className="flex-1 min-w-0 space-y-4">
              {detail.hasNextPage && (
                <button
                  className="control"
                  type="button"
                  disabled={detail.isFetchingNextPage}
                  onClick={() => void detail.fetchNextPage()}
                >
                  {detail.isFetchingNextPage
                    ? "Loading…"
                    : "Load earlier messages"}
                </button>
              )}
              {rows.map((row) => (
                <MessageCard
                  key={row.id}
                  row={row}
                  live={activeRun?.response_id === row.id ? activeRun : null}
                  mutable={enabled && !busy && !savedHead}
                  responseEnabled={enabled && !busy}
                  onEdit={(content) => edit(row, content)}
                  onRegenerate={() => regenerate(row)}
                  onRemoveFile={removeFile}
                  fileRemovalDisabled={action.busy || uploading}
                  refreshFiles={refresh}
                  exportText={(id) =>
                    mutate((csrf) => exportAiResponse(csrf, id))
                  }
                  save={async (id, saved) => {
                    await mutate((csrf) => saveAiResponse(csrf, id, saved));
                    await refresh();
                  }}
                  follow={async (item) => {
                    if (files.length)
                      throw new Error(
                        "Remove draft attachments before changing context.",
                      );
                    if (item.context) {
                      const label = await mutate((csrf) =>
                        resolveResearchContext(csrf, item.context!),
                      );
                      setResearch(item.context);
                      setHandoff({
                        scope: scope ?? "",
                        context: item.context,
                        label,
                        question: item.question,
                        from: "/ai",
                      });
                    } else {
                      setResearch(null);
                      setHandoff(null);
                    }
                    setContextMarket(null);
                    setDraft(item.question);
                    composer.current?.focus();
                  }}
                />
              ))}
            </div>
          ) : research && handoff ? (
            <section
              className="space-y-3 rounded-xl border shell-divider p-3 sm:p-4"
              aria-label="Attached research context"
            >
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="min-w-0">
                  <h2>Attached research context</h2>
                  <p className="secondary-text text-sm">
                    Review your question and select Send when ready.
                  </p>
                </div>
                <Link className="control" href={handoff.from}>
                  Back to research
                </Link>
              </div>
              <ResearchChip
                label={handoff.label}
                remove={() => setResearch(null)}
                change={handoff.from}
              />
            </section>
          ) : files.length ? null : (
            <div className="flex flex-1 flex-col justify-center gap-3 py-2 sm:gap-5 sm:py-5 max-w-2xl mx-auto w-full">
              <div className="space-y-2 text-center">
                <h2>What would you like to research?</h2>
                <p className="secondary-text text-sm">
                  Ask in plain language or pick a starter question.
                </p>
              </div>
              <div className="grid gap-2 sm:grid-cols-2">
                {starters.map((question) => (
                  <button
                    type="button"
                    disabled={!enabled || busy}
                    className="control justify-between text-start min-h-11 sm:min-h-16"
                    key={question}
                    onClick={() => {
                      setDraft(question);
                      composer.current?.focus();
                    }}
                  >
                    <span>{question}</span>
                    <span aria-hidden="true">→</span>
                  </button>
                ))}
              </div>
            </div>
          )}
          {activeId && (
            <div
              role="status"
              className="flex flex-wrap items-center justify-between gap-2"
            >
              <span className="secondary-text text-sm">
                {activeRun?.conversation_id === selected
                  ? activeRun?.tool_status || "Generating response…"
                  : "Another conversation is generating…"}
              </span>
              <button
                type="button"
                className="control"
                disabled={stop.busy}
                onClick={cancel}
              >
                Stop generation
              </button>
            </div>
          )}
          {savedHead && (
            <div className="panel p-3 space-y-2">
              <p className="secondary-text text-sm">
                Viewing a saved response in its original conversation branch.
              </p>
              <button
                type="button"
                className="control"
                onClick={() => {
                  setSavedHead(null);
                  window.history.replaceState(
                    null,
                    "",
                    `/ai?${new URLSearchParams({ conversation: selected })}`,
                  );
                }}
              >
                Resume latest conversation
              </button>
              <Link className="account-link ml-2" href="/library">
                Back to Library
              </Link>
            </div>
          )}
          <form
            hidden={Boolean(savedHead)}
            className="space-y-2 mt-auto min-w-0"
            onSubmit={(event) => {
              event.preventDefault();
              submit();
            }}
          >
            <div className="panel p-2 sm:p-3 space-y-2">
              {research && handoff ? (
                rows.length > 0 && (
                  <ResearchChip
                    label={handoff.label}
                    remove={() => setResearch(null)}
                    change={handoff.from}
                  />
                )
              ) : context ? (
                <ContextChip
                  context={context}
                  remove={() => setContextMarket(null)}
                />
              ) : (
                enabled && (
                  <label className="secondary-text text-xs flex flex-wrap gap-2 items-center">
                    Example context
                    <select
                      className="control max-w-full min-w-0 flex-1 sm:flex-none"
                      value=""
                      disabled={busy}
                      onChange={(event) =>
                        setContextMarket(
                          event.target.value === "US"
                            ? "US"
                            : event.target.value === "IN"
                              ? "IN"
                              : null,
                        )
                      }
                    >
                      <option value="">None</option>
                      {contexts.map((item) => (
                        <option key={item.market} value={item.market}>
                          {item.label}
                        </option>
                      ))}
                    </select>
                  </label>
                )
              )}
              <label htmlFor="ai-composer" className="sr-only">
                Ask a financial question
              </label>
              {filesEnabled && limits && (
                <>
                  {pendingFile && (
                    <div className="panel p-3 space-y-2">
                      <p className="wrap-anywhere text-sm">
                        Attach {pendingFile.label || pendingFile.filename} from
                        Library?
                      </p>
                      <div className="flex flex-wrap gap-2">
                        <button
                          type="button"
                          className="control"
                          disabled={busy}
                          onClick={() => void attachLibrary([pendingFile])}
                        >
                          Attach selected file
                        </button>
                        <button
                          type="button"
                          className="control"
                          onClick={() => setPendingFile(null)}
                        >
                          Cancel
                        </button>
                      </div>
                    </div>
                  )}
                  <DraftAttachments
                    files={files}
                    limits={limits}
                    busy={busy}
                    change={(draftKey, selection) =>
                      setFiles((prior) =>
                        prior.map((item) =>
                          item.key === draftKey ? { ...item, selection } : item,
                        ),
                      )
                    }
                    remove={removeDraft}
                  />
                  {totalPages > limits.max_pdf_pages && (
                    <p role="alert" className="text-sm text-[var(--error)]">
                      Select at most {limits.max_pdf_pages} PDF pages across all
                      files.
                    </p>
                  )}
                  <input
                    ref={filePicker}
                    className="hidden"
                    type="file"
                    multiple
                    aria-label="Select synthetic files"
                    accept=".pdf,.csv,.xlsx,.png,.jpg,.jpeg,.txt,.docx"
                    onChange={(event) => {
                      const chosen = Array.from(event.target.files ?? []);
                      event.target.value = "";
                      void attach(chosen);
                    }}
                  />
                </>
              )}
              <textarea
                ref={composer}
                id="ai-composer"
                className="field resize-y"
                rows={2}
                placeholder="Ask a financial question..."
                value={draft}
                maxLength={status.data?.message_limit ?? 2000}
                disabled={!enabled || action.busy}
                onChange={(event) => setDraft(event.target.value)}
                onKeyDown={(event) => {
                  if (
                    event.key === "Enter" &&
                    (event.ctrlKey || event.metaKey)
                  ) {
                    event.preventDefault();
                    submit();
                  }
                }}
              />
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap gap-2">
                  <button
                    className="control min-w-11"
                    type="button"
                    disabled={
                      !filesEnabled ||
                      busy ||
                      files.length >= (limits?.max_files ?? 3)
                    }
                    title={
                      filesEnabled
                        ? "Attach a non-sensitive synthetic example"
                        : "Private file analysis is unavailable."
                    }
                    aria-label={filesEnabled ? "Attach" : "Attach (off)"}
                    onClick={() => filePicker.current?.click()}
                  >
                    <svg
                      className="sm:hidden"
                      aria-hidden="true"
                      viewBox="0 0 24 24"
                      width="18"
                      height="18"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="1.7"
                    >
                      <path
                        d="m8 12 6-6a4 4 0 0 1 6 6l-9 9a6 6 0 0 1-8-8l10-10"
                        strokeLinecap="round"
                      />
                    </svg>
                    <span className="hidden sm:inline">
                      {filesEnabled ? "Attach" : "Attach (off)"}
                    </span>
                  </button>
                  {filesEnabled && limits && (
                    <Dialog
                      title="Choose from Library"
                      trigger="Choose from Library"
                      disabled={busy || files.length >= limits.max_files}
                    >
                      {(close) => (
                        <LibraryFilePicker
                          files={files}
                          limits={limits}
                          close={close}
                          attach={(chosen) => void attachLibrary(chosen)}
                        />
                      )}
                    </Dialog>
                  )}
                  <button
                    className="control min-w-11"
                    type="button"
                    disabled
                    title="Web grounding is unavailable."
                    aria-label="Web search (off)"
                  >
                    <svg
                      className="sm:hidden"
                      aria-hidden="true"
                      viewBox="0 0 24 24"
                      width="18"
                      height="18"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="1.7"
                    >
                      <circle cx="12" cy="12" r="9" />
                      <path d="M3 12h18M12 3c-5 5-5 13 0 18M12 3c5 5 5 13 0 18" />
                    </svg>
                    <span className="hidden sm:inline">Web search (off)</span>
                  </button>
                </div>
                <button
                  className="control"
                  data-variant="primary"
                  type="submit"
                  disabled={!enabled || busy || filesBlocked || !draft.trim()}
                >
                  Send <span aria-hidden="true">↑</span>
                </button>
              </div>
            </div>
            <p className="secondary-text text-xs">
              {filesEnabled && limits
                ? `Synthetic files only. Do not attach private or sensitive documents. ${files.length} of ${limits.max_files} files · 3 MiB per file · ${limits.max_pdf_pages} PDF pages per message. Files stay local; select Send to analyze.`
                : "Private file analysis is unavailable. Your text composer and research context still work in the local preview."}{" "}
              Live data and web search are unavailable.
            </p>
          </form>
        </section>
      </div>
    </div>
  );
}

function ResearchChip({
  label,
  remove,
  change,
}: {
  label: ResearchLabel;
  remove: () => void;
  change: string;
}) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <span className="min-w-0 max-w-full text-sm font-semibold wrap-anywhere">
        {label.label}
      </span>
      <span className="secondary-text text-xs">
        {label.mode === "synthetic" ? "Synthetic" : "Hypothetical"}
      </span>
      <Dialog title="Research context" trigger="Inspect">
        {(close) => (
          <>
            <p className="wrap-anywhere">{label.label}</p>
            {label.details.map((detail, index) => (
              <p key={index} className="secondary-text text-sm wrap-anywhere">
                {detail}
              </p>
            ))}
            <p className="secondary-text text-sm">
              {label.mode === "synthetic"
                ? "FinFetch synthetic dataset. No live market data."
                : "Hypothetical calculation with your entered assumptions."}
            </p>
            <Link className="control" href={change}>
              Change context
            </Link>
            <button className="control" type="button" onClick={close}>
              Close
            </button>
          </>
        )}
      </Dialog>
      <button className="control" type="button" onClick={remove}>
        Remove research context
      </button>
    </div>
  );
}

function ScreenReview({ proposal }: { proposal: ScreenSpec }) {
  const [market, setMarket] = useState(proposal.market);
  const [condition, setCondition] = useState(proposal.filters[0]?.op ?? "gte");
  const [percent, setPercent] = useState(
    shiftDecimal(proposal.filters[0]?.value ?? "0", 2),
  );
  const [error, setError] = useState("");
  const router = useRouter();
  return (
    <form
      className="space-y-3 rounded-lg border shell-divider p-3"
      aria-label="Review screener filters"
      onSubmit={(event) => {
        event.preventDefault();
        if (!/^-?[0-9]{1,8}(?:\.[0-9]{1,6})?$/.test(percent.trim())) {
          setError("Enter a valid percentage.");
          return;
        }
        const result = screenSpec.safeParse({
          market,
          exchange: null,
          filters: [
            {
              field: "net_margin",
              op: condition,
              value: shiftDecimal(percent.trim(), -2),
            },
          ],
          sort: proposal.sort,
        });
        if (!result.success) {
          setError("Check the screener filter.");
          return;
        }
        router.push(screenerHref(result.data));
      }}
    >
      <p className="font-semibold">Review screener filters</p>
      <div className="grid gap-3 sm:grid-cols-3">
        <label className="block text-sm">
          Market
          <select
            className="field mt-1"
            value={market}
            onChange={(event) =>
              setMarket(event.target.value === "IN" ? "IN" : "US")
            }
          >
            <option value="US">United States</option>
            <option value="IN">India</option>
          </select>
        </label>
        <label className="block text-sm">
          Net margin
          <select
            className="field mt-1"
            value={condition}
            onChange={(event) =>
              setCondition(event.target.value === "lte" ? "lte" : "gte")
            }
          >
            <option value="gte">At least</option>
            <option value="lte">At most</option>
          </select>
        </label>
        <Field
          label="Threshold (%)"
          inputMode="decimal"
          value={percent}
          maxLength={16}
          onChange={(event) => setPercent(event.target.value)}
        />
      </div>
      <Feedback error>{error}</Feedback>
      <button className="control" data-variant="primary" type="submit">
        Apply filters
      </button>
    </form>
  );
}

function ContextChip({
  context,
  remove,
}: {
  context: AiContext;
  remove: () => void;
}) {
  return (
    <div className="flex flex-wrap gap-2 items-center">
      <Dialog
        title="Example company context"
        trigger={`${context.symbol} · ${context.label}`}
      >
        {(close) => (
          <>
            <p>
              {context.label} · {context.exchange} · {context.currency}
            </p>
            <p className="secondary-text text-sm">
              Synthetic example listing. No real market data included.
            </p>
            <button type="button" className="control" onClick={close}>
              Close
            </button>
          </>
        )}
      </Dialog>
      <button type="button" className="control" onClick={remove}>
        Remove context
      </button>
    </div>
  );
}

function ConversationActions({
  row,
  rename,
  remove,
  disabled,
}: {
  row: Conversation;
  rename: (title: string) => Promise<void>;
  remove: () => Promise<void>;
  disabled: boolean;
}) {
  return (
    <div className="flex flex-wrap gap-2">
      <Dialog title="Rename conversation" trigger="Rename" disabled={disabled}>
        {(close) => (
          <RenameForm
            title={row.title}
            save={async (name) => {
              await rename(name);
              close();
            }}
            close={close}
          />
        )}
      </Dialog>
      <Dialog title="Delete conversation?" trigger="Delete" disabled={disabled}>
        {(close) => (
          <DeleteForm
            title={row.title}
            remove={async () => {
              await remove();
              close();
            }}
            close={close}
          />
        )}
      </Dialog>
    </div>
  );
}

function RenameForm({
  title,
  save,
  close,
}: {
  title: string;
  save: (value: string) => Promise<void>;
  close: () => void;
}) {
  const [name, setName] = useState(title);
  const action = useAction();
  return (
    <form
      className="space-y-3"
      onSubmit={(event) => {
        event.preventDefault();
        void action.run(() => save(name.trim()));
      }}
    >
      <Field
        label="Conversation title"
        value={name}
        required
        maxLength={100}
        onChange={(event) => setName(event.target.value)}
      />
      <Feedback error>{action.error}</Feedback>
      <div className="flex flex-wrap gap-2">
        <button className="control" type="button" onClick={close}>
          Cancel
        </button>
        <Submit busy={action.busy} disabled={!name.trim()}>
          Save
        </Submit>
      </div>
    </form>
  );
}

function DeleteForm({
  title,
  remove,
  close,
}: {
  title: string;
  remove: () => Promise<void>;
  close: () => void;
}) {
  const action = useAction();
  return (
    <div className="space-y-3">
      <p className="wrap-anywhere">
        Delete “{title}” and its messages from your account?
      </p>
      <Feedback error>{action.error}</Feedback>
      <div className="flex flex-wrap gap-2">
        <button className="control" type="button" onClick={close}>
          Cancel
        </button>
        <button
          className="control"
          type="button"
          data-variant="danger"
          disabled={action.busy}
          onClick={() => void action.run(remove)}
        >
          Delete conversation
        </button>
      </div>
    </div>
  );
}

function MessageCard({
  row,
  live,
  mutable,
  responseEnabled,
  onEdit,
  onRegenerate,
  onRemoveFile,
  fileRemovalDisabled,
  refreshFiles,
  exportText,
  save,
  follow,
}: {
  row: AiMessage;
  live: AiRun | null | undefined;
  mutable: boolean;
  responseEnabled: boolean;
  onEdit: (text: string) => Promise<void>;
  onRegenerate: () => void;
  onRemoveFile: (id: string) => Promise<void>;
  fileRemovalDisabled: boolean;
  refreshFiles: () => Promise<void>;
  exportText: (id: string) => Promise<string>;
  save: (id: string, saved: boolean) => Promise<void>;
  follow: (item: Suggestion) => Promise<void>;
}) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(row.content);
  const action = useAction();
  const result = live ?? row.run;
  const content = result?.content ?? row.content;
  const user = row.role === "user";
  return (
    <article
      aria-label={user ? "Your message" : "FinFetch AI response"}
      className={`rounded-xl p-3 sm:p-4 space-y-2 min-w-0 ${user ? "bg-[var(--neutral-hover)]" : "border shell-divider"}`}
    >
      <div className="flex flex-wrap justify-between items-center gap-2">
        <p className="text-sm font-semibold">{user ? "You" : "FinFetch AI"}</p>
        <time className="secondary-text text-xs" dateTime={row.created_at}>
          {new Date(row.created_at).toLocaleTimeString([], {
            hour: "2-digit",
            minute: "2-digit",
          })}
        </time>
      </div>
      {row.context && (
        <p className="secondary-text text-xs">
          {row.context.symbol} · {row.context.label} · Synthetic context
        </p>
      )}
      {row.research && (
        <p className="secondary-text text-xs wrap-anywhere">
          {row.research.label}
        </p>
      )}
      {row.attachments.map((file) => (
        <SentAttachment
          key={file.id}
          file={file}
          remove={onRemoveFile}
          busy={fileRemovalDisabled}
          refresh={refreshFiles}
        />
      ))}
      {editing ? (
        <form
          className="space-y-2"
          onSubmit={(event) => {
            event.preventDefault();
            void action.run(async () => {
              await onEdit(text.trim());
              setEditing(false);
            });
          }}
        >
          <label className="block text-sm font-medium">
            Editing user message
            <textarea
              className="field mt-1"
              rows={3}
              maxLength={2000}
              value={text}
              onChange={(event) => setText(event.target.value)}
            />
          </label>
          <Feedback error>{action.error}</Feedback>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              className="control"
              onClick={() => setEditing(false)}
            >
              Cancel
            </button>
            <Submit busy={action.busy} disabled={!mutable || !text.trim()}>
              Save &amp; resubmit
            </Submit>
          </div>
        </form>
      ) : (
        <p className="whitespace-pre-wrap wrap-anywhere">
          {content || (isActive(result) ? "Preparing response…" : "")}
        </p>
      )}
      {result?.state === "cancelled" && (
        <p className="secondary-text text-sm">
          {content
            ? "Generation stopped. Partial response preserved."
            : "Generation stopped. Your question is preserved."}
        </p>
      )}
      {result?.state === "failed" && (
        <p className="rounded-lg p-3 text-sm bg-[var(--error-bg)] text-[var(--error)]">
          Could not generate response. Your question is preserved.
        </p>
      )}
      {result?.screen_proposal && (
        <ScreenReview proposal={result.screen_proposal} />
      )}
      {result?.state === "completed" && result.presentation && (
        <ResponseEvidence data={result.presentation} />
      )}
      {result?.state === "completed" &&
        (result.presentation || result.saved || result.can_save) && (
          <ResponseActions
            run={result}
            enabled={responseEnabled}
            followEnabled={mutable}
            exportText={() => exportText(result.id)}
            save={() => save(result.id, Boolean(result.saved))}
            follow={follow}
          />
        )}
      {Boolean(result?.choices?.length) && (
        <ul aria-label="Matching listings" className="space-y-2">
          {result?.choices?.map((choice) => (
            <li key={choice.instrument_id}>
              <Link
                className="control text-start wrap-anywhere"
                href={companyHref(
                  choice.instrument_id,
                  choice.market,
                  "overview",
                )}
              >
                {choice.label}
              </Link>
            </li>
          ))}
        </ul>
      )}
      {user ? (
        !editing && (
          <button
            type="button"
            className="control"
            data-variant="quiet"
            disabled={
              !mutable ||
              row.attachments.some((file) => file.state === "unavailable")
            }
            onClick={() => {
              setText(row.content);
              setEditing(true);
            }}
          >
            Edit &amp; resubmit
          </button>
        )
      ) : (
        <button
          type="button"
          className="control"
          data-variant="quiet"
          disabled={!mutable || isActive(result)}
          onClick={onRegenerate}
        >
          {result?.state === "failed" || result?.state === "cancelled"
            ? "Retry"
            : "Regenerate"}
        </button>
      )}
    </article>
  );
}
