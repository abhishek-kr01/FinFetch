"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import Image from "next/image";
import {
  Dialog,
  Feedback,
  Field,
  Submit,
  useAction,
} from "@/components/account/controls";
import { useAccount } from "@/components/account/provider";
import {
  defaultSelection,
  PromoteFile,
  ScopeEditor,
  scopeLabel,
  sizeLabel,
} from "@/components/ai-attachments";
import {
  downloadAttachment,
  previewAttachment,
  readAttachment,
  readConversations,
  readFileImpact,
  uploadAttachment,
  renameAttachment,
  deleteAttachment,
  type Attachment,
  type AttachmentLimits,
  type FileSelection,
} from "@/lib/api/ai";
import { setAiFileHandoff } from "@/lib/ai-handoff";

type Change = (
  work: (csrf: string) => Promise<unknown>,
  message: string,
) => Promise<void>;
const limits: AttachmentLimits = {
  max_file_bytes: 3 * 1024 * 1024,
  max_files: 3,
  max_total_bytes: 9 * 1024 * 1024,
  account_bytes: 100 * 1024 * 1024,
  max_pdf_pages: 20,
  max_selection_cells: 400,
};
const formats = ".pdf,.csv,.xlsx,.png,.jpg,.jpeg,.txt,.docx";
const date = (stamp: string | null | undefined) =>
  stamp
    ? new Intl.DateTimeFormat("en-GB", {
        dateStyle: "medium",
        timeStyle: "short",
      }).format(new Date(stamp))
    : "Unavailable";

export function FileUpload({
  enabled,
  change,
}: {
  enabled: boolean;
  change: Change;
}) {
  return (
    <Dialog
      title="Upload to Library"
      trigger="Upload file"
      primary
      disabled={!enabled}
    >
      {(close) => <UploadForm close={close} change={change} />}
    </Dialog>
  );
}

function UploadForm({ close, change }: { close: () => void; change: Change }) {
  const [file, setFile] = useState<File | null>(null);
  const action = useAction();
  return (
    <form
      className="space-y-3"
      onSubmit={(event) => {
        event.preventDefault();
        if (file)
          void action.run(async () => {
            if (file.size === 0 || file.size > limits.max_file_bytes)
              throw new Error("Choose a non-empty file up to 3 MiB.");
            await change(
              (csrf) => uploadAttachment(csrf, null, file),
              "File saved to Library.",
            );
            close();
          });
      }}
    >
      <p className="text-sm secondary-text">
        Synthetic example files only. Files saved here remain until deletion.
      </p>
      <p className="text-sm">
        PDF, CSV, XLSX, PNG, JPG, TXT, DOCX · 3 MiB per file
      </p>
      <label className="block space-y-2 text-sm font-medium">
        Choose file
        <input
          type="file"
          className="field"
          accept={formats}
          onChange={(event) => setFile(event.target.files?.[0] ?? null)}
        />
      </label>
      <Feedback error>{action.error}</Feedback>
      {action.busy && <p role="status">Uploading and checking file…</p>}
      <div className="flex flex-wrap justify-end gap-2">
        <button
          type="button"
          className="control"
          onClick={close}
          disabled={action.busy}
        >
          Cancel
        </button>
        <Submit busy={action.busy} disabled={!file}>
          Save to Library
        </Submit>
      </div>
    </form>
  );
}

export function FileRow({
  file,
  change,
}: {
  file: Attachment;
  change: Change;
}) {
  const action = useAction();
  const title = file.label || file.filename || "Unavailable file";
  const ready = file.state === "ready";
  return (
    <article className="p-3 sm:p-4 min-w-0 flex flex-wrap items-start gap-3">
      <span
        aria-hidden="true"
        className="rounded-lg bg-[var(--neutral-hover)] text-[var(--brand)] p-2"
      >
        <svg
          width="24"
          height="24"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.6"
        >
          <path d="M6 3h8l4 4v14H6zM14 3v5h4M9 12h6M9 16h6" />
        </svg>
      </span>
      <div className="min-w-0 flex-1 space-y-1">
        <h2 className="font-semibold text-base leading-6 wrap-anywhere">
          {title}
        </h2>
        {file.label && (
          <p className="secondary-text text-xs wrap-anywhere">
            {file.filename}
          </p>
        )}
        <p className="text-sm">
          <span
            className={
              ready ? "text-[var(--success)]" : "text-[var(--warning)]"
            }
          >
            {ready ? "Ready" : "Unavailable"}
          </span>{" "}
          · {file.scope === "library" ? "Library" : "Chat-only"}
        </p>
        <p className="secondary-text text-sm wrap-anywhere">
          {[
            file.format?.toUpperCase(),
            sizeLabel(file.size_bytes),
            file.details?.pages
              ? `${file.details.pages} ${file.details.pages === 1 ? "page" : "pages"}`
              : file.details?.sheets
                ? `${file.details.sheets.length} ${file.details.sheets.length === 1 ? "sheet" : "sheets"}`
                : null,
            file.original_available === false ? "Sanitized image" : null,
            file.scope === "library"
              ? `Saved ${date(file.saved_at)}`
              : `Expires ${date(file.expires_at)}`,
          ]
            .filter(Boolean)
            .join(" · ")}
        </p>
        <Feedback error>{action.error}</Feedback>
      </div>
      <div className="basis-full sm:basis-auto flex flex-wrap gap-2 items-center">
        {ready && (
          <>
            {file.scope === "chat" && (
              <PromoteFile
                file={file}
                done={async () => {
                  await change(async () => {}, "File saved to Library.");
                }}
              />
            )}
            <Dialog
              title="File preview"
              trigger="Preview"
              triggerLabel={`Preview ${title}`}
            >
              {(close) => <Preview file={file} close={close} />}
            </Dialog>
            {file.scope === "library" && (
              <Dialog
                title="Attach to chat"
                trigger="Attach to chat"
                triggerLabel={`Attach to chat ${title}`}
              >
                {(close) => <AttachToChat file={file} close={close} />}
              </Dialog>
            )}
            <button
              type="button"
              className="control"
              disabled={action.busy}
              onClick={() => void action.run(() => downloadAttachment(file))}
            >
              {file.original_available === false
                ? "Download stored image"
                : "Download original"}
            </button>
          </>
        )}
        <div className="[&>button]:min-w-11">
          <Dialog
            title="File actions"
            trigger="···"
            triggerLabel={`Actions for ${title}`}
          >
            {(close) => (
              <FileActions file={file} change={change} close={close} />
            )}
          </Dialog>
        </div>
      </div>
    </article>
  );
}

function Preview({ file, close }: { file: Attachment; close: () => void }) {
  const account = useAccount(true);
  const current = useQuery({
    queryKey: [
      "account",
      "library",
      account.data?.session_scope,
      "file",
      file.id,
    ],
    queryFn: ({ signal }) => readAttachment(file.id, signal),
    refetchInterval: 5000,
    gcTime: 0,
    retry: false,
  });
  const [selection, setSelection] = useState<FileSelection | undefined>(() =>
    defaultSelection(file, limits),
  );
  const [choosing, setChoosing] = useState(false);
  const [result, setResult] = useState<Awaited<
    ReturnType<typeof previewAttachment>
  > | null>(null);
  const action = useAction();
  if (current.isPending || current.isError || current.data?.state !== "ready")
    return (
      <div className="space-y-3">
        <p role="status">
          {current.isPending
            ? "Checking file access…"
            : "The file is unavailable for preview or download."}
        </p>
        <button className="control" onClick={close}>
          Close
        </button>
      </div>
    );
  return (
    <div className="space-y-3">
      <h3 className="font-medium wrap-anywhere">{file.filename}</h3>
      <p className="secondary-text text-sm">
        {file.format?.toUpperCase()} · {sizeLabel(file.size_bytes)} ·{" "}
        {file.scope === "library"
          ? "Remains until deletion"
          : `Expires ${date(file.expires_at)}`}
      </p>
      {choosing ? (
        <ScopeEditor
          file={file}
          selection={selection}
          limits={limits}
          close={() => setChoosing(false)}
          save={(value) => {
            setSelection(value);
            setResult(null);
          }}
        />
      ) : (
        <>
          <p className="text-sm">{scopeLabel(selection)}</p>
          <div className="flex flex-wrap gap-2">
            <button className="control" onClick={() => setChoosing(true)}>
              Choose scope
            </button>
            <button
              className="control"
              data-variant="primary"
              disabled={!selection || action.busy}
              onClick={() =>
                void action.run(async () => {
                  if (!selection || !account.data?.csrf) return;
                  setResult(null);
                  setResult(
                    await previewAttachment(account.data.csrf, selection),
                  );
                })
              }
            >
              Load preview
            </button>
          </div>
        </>
      )}
      {result && (
        <section
          aria-label="Bounded preview"
          className="space-y-2 max-h-80 overflow-auto rounded-lg border shell-divider p-3"
        >
          <p className="whitespace-pre-wrap text-sm wrap-anywhere">
            {result.summary}
          </p>
          {result.text && (
            <pre className="whitespace-pre-wrap text-sm wrap-anywhere">
              {result.text}
            </pre>
          )}
          {result.image && result.image_mime && (
            <Image
              unoptimized
              width={file.details?.width ?? 1}
              height={file.details?.height ?? 1}
              className="max-w-full max-h-64 object-contain"
              alt="Sanitized file preview"
              src={`data:${result.image_mime};base64,${result.image}`}
            />
          )}
        </section>
      )}
      <Feedback error>{action.error}</Feedback>
      <div className="flex flex-wrap justify-end gap-2">
        <button
          className="control"
          disabled={action.busy}
          onClick={() => void action.run(() => downloadAttachment(file))}
        >
          {file.original_available === false
            ? "Download stored image"
            : "Download original"}
        </button>
        <button className="control" onClick={close}>
          Close
        </button>
      </div>
    </div>
  );
}

function AttachToChat({
  file,
  close,
}: {
  file: Attachment;
  close: () => void;
}) {
  const scope = useAccount(true).data?.session_scope;
  const router = useRouter();
  const chats = useQuery({
    queryKey: ["account", "ai", scope, "lists"],
    queryFn: ({ signal }) => readConversations(signal),
    gcTime: 0,
  });
  const [chat, setChat] = useState("");
  const action = useAction();
  return (
    <div className="space-y-3">
      <p className="wrap-anywhere">
        Prepare “{file.filename}” in a conversation. Review its scope before
        sending.
      </p>
      <label className="block space-y-1 text-sm">
        Conversation
        <select
          className="field"
          value={chat}
          onChange={(event) => setChat(event.target.value)}
        >
          <option value="">New conversation</option>
          {chats.data?.map((row) => (
            <option value={row.id} key={row.id}>
              {row.title}
            </option>
          ))}
        </select>
      </label>
      <Feedback error>{action.error}</Feedback>
      <div className="flex flex-wrap gap-2 justify-end">
        <button className="control" onClick={close}>
          Cancel
        </button>
        <button
          className="control"
          data-variant="primary"
          disabled={action.busy || !scope}
          onClick={() =>
            void action.run(async () => {
              const current = await readAttachment(file.id);
              if (
                current.state !== "ready" ||
                current.scope !== "library" ||
                !scope
              )
                throw new Error("File is unavailable.");
              setAiFileHandoff(scope, current);
              close();
              router.push(
                chat
                  ? `/ai?${new URLSearchParams({ conversation: chat })}`
                  : "/ai",
              );
            })
          }
        >
          Continue to chat
        </button>
      </div>
    </div>
  );
}

function FileActions({
  file,
  change,
  close,
}: {
  file: Attachment;
  change: Change;
  close: () => void;
}) {
  const [mode, setMode] = useState<"actions" | "rename" | "delete">("actions");
  const [title, setTitle] = useState(file.label || file.filename || "File");
  const scope = useAccount(true).data?.session_scope;
  const impact = useQuery({
    queryKey: ["account", "library", scope, "impact", file.id],
    queryFn: ({ signal }) => readFileImpact(file.id, signal),
    enabled: mode === "delete",
    gcTime: 0,
  });
  const action = useAction();
  if (mode === "rename")
    return (
      <form
        className="space-y-3"
        onSubmit={(event) => {
          event.preventDefault();
          void action.run(async () => {
            await change(
              (csrf) => renameAttachment(csrf, file.id, title.trim()),
              "File renamed.",
            );
            close();
          });
        }}
      >
        <Field
          label="File label"
          value={title}
          maxLength={120}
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
  if (mode === "delete")
    return (
      <div className="space-y-3">
        <h3 className="font-medium">Delete file?</h3>
        <p className="wrap-anywhere">
          Deleting “{file.filename}” removes the stored file and invalidates
          affected responses across your conversations. Existing downloaded
          copies may remain.
        </p>
        {impact.isPending ? (
          <p role="status">Checking affected references…</p>
        ) : impact.isSuccess ? (
          <p className="text-sm">
            {impact.data.conversations} affected conversations ·{" "}
            {impact.data.saved_responses} saved AI responses
          </p>
        ) : (
          <Feedback error>
            Could not check affected references. Retry before deleting.
          </Feedback>
        )}
        <Feedback error>{action.error}</Feedback>
        <div className="flex flex-wrap gap-2 justify-end">
          <button className="control" onClick={close}>
            Cancel
          </button>
          <button
            className="control"
            data-variant="danger"
            disabled={action.busy || !impact.isSuccess}
            onClick={() =>
              void action.run(async () => {
                await change(
                  (csrf) => deleteAttachment(csrf, file.id),
                  "File deleted.",
                );
                close();
                requestAnimationFrame(() =>
                  document.getElementById("library-search")?.focus(),
                );
              })
            }
          >
            Delete file
          </button>
        </div>
      </div>
    );
  return (
    <div className="space-y-3">
      <p className="wrap-anywhere">{file.filename}</p>
      <p className="secondary-text text-sm">Uploaded {date(file.created_at)}</p>
      <div className="flex flex-wrap gap-2">
        <button className="control" onClick={() => setMode("rename")}>
          Rename
        </button>
        <button className="control" onClick={() => setMode("delete")}>
          Delete file
        </button>
        <button className="control" onClick={close}>
          Close
        </button>
      </div>
    </div>
  );
}
