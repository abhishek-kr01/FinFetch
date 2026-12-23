"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useAccount } from "@/components/account/provider";
import { readFiles, promoteAttachment } from "@/lib/api/ai";
import {
  Dialog,
  Field,
  Feedback,
  useAction,
} from "@/components/account/controls";
import type { Attachment, AttachmentLimits, FileSelection } from "@/lib/api/ai";

export type DraftFile = {
  key: string;
  name: string;
  file?: Attachment;
  selection?: FileSelection;
  error?: string;
};

function columnName(column: number) {
  return column <= 26
    ? String.fromCharCode(64 + column)
    : "A" + String.fromCharCode(64 + column - 26);
}

export function defaultSelection(
  file: Attachment,
  limits: AttachmentLimits,
): FileSelection | undefined {
  const details = file.details;
  if (details?.pages) {
    return details.pages <= limits.max_pdf_pages
      ? { file_id: file.id, page_from: 1, page_to: details.pages }
      : undefined;
  }
  const sheet = details?.sheets?.[0];
  if (sheet) {
    return sheet.rows * sheet.columns <= limits.max_selection_cells
      ? {
          file_id: file.id,
          sheet: sheet.name,
          cell_range: `A1:${columnName(sheet.columns)}${sheet.rows}`,
        }
      : undefined;
  }
  return { file_id: file.id };
}

export function scopeLabel(selection?: FileSelection | null) {
  if (!selection) return "Choose scope";
  if (selection.page_from)
    return `Pages ${selection.page_from}–${selection.page_to}`;
  if (selection.sheet)
    return `Sheet “${selection.sheet}” · ${selection.cell_range}`;
  return "Entire file";
}

export function sizeLabel(bytes: number | null) {
  if (bytes === null) return "";
  if (bytes < 1024) return `${bytes} B`;
  return bytes < 1024 * 1024
    ? `${Math.ceil(bytes / 1024)} KiB`
    : `${(bytes / (1024 * 1024)).toFixed(1)} MiB`;
}

export function ScopeEditor({
  file,
  selection,
  limits,
  close,
  save,
}: {
  file: Attachment;
  selection?: FileSelection;
  limits: AttachmentLimits;
  close: () => void;
  save: (scope: FileSelection) => void;
}) {
  const [start, setStart] = useState(String(selection?.page_from ?? 1));
  const [end, setEnd] = useState(
    String(
      selection?.page_to ??
        Math.min(file.details?.pages ?? 1, limits.max_pdf_pages),
    ),
  );
  const [sheet, setSheet] = useState(
    selection?.sheet ?? file.details?.sheets?.[0]?.name ?? "",
  );
  const [range, setRange] = useState(selection?.cell_range ?? "A1:A1");
  const [error, setError] = useState("");
  const pages = file.details?.pages;
  const sheets = file.details?.sheets ?? [];
  const selectedSheet = sheets.find((row) => row.name === sheet);
  function apply() {
    if (pages) {
      const first = Number(start);
      const last = Number(end);
      if (
        !Number.isInteger(first) ||
        !Number.isInteger(last) ||
        first < 1 ||
        last > pages ||
        last < first ||
        last - first + 1 > limits.max_pdf_pages
      ) {
        setError(`Choose up to ${limits.max_pdf_pages} pages within this PDF.`);
        return;
      }
      save({ file_id: file.id, page_from: first, page_to: last });
    } else if (selectedSheet) {
      const match =
        /^([A-Z]{1,2})([1-9][0-9]{0,3}):([A-Z]{1,2})([1-9][0-9]{0,3})$/.exec(
          range.toUpperCase().trim(),
        );
      const col = (value: string) =>
        [...value].reduce((sum, char) => sum * 26 + char.charCodeAt(0) - 64, 0);
      if (
        !match ||
        col(match[1]!) > col(match[3]!) ||
        Number(match[2]) > Number(match[4]) ||
        col(match[3]!) > selectedSheet.columns ||
        Number(match[4]) > selectedSheet.rows ||
        (col(match[3]!) - col(match[1]!) + 1) *
          (Number(match[4]) - Number(match[2]) + 1) >
          limits.max_selection_cells
      ) {
        setError(
          `Choose a valid range of up to ${limits.max_selection_cells} cells.`,
        );
        return;
      }
      save({ file_id: file.id, sheet, cell_range: range.trim().toUpperCase() });
    } else {
      save({ file_id: file.id });
    }
    close();
  }
  return (
    <>
      <p className="font-medium wrap-anywhere">{file.filename}</p>
      {pages ? (
        <>
          <p className="secondary-text text-sm">
            {pages} total pages. Select up to {limits.max_pdf_pages}.
          </p>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field
              label="From page"
              type="number"
              min={1}
              max={pages}
              value={start}
              onChange={(event) => setStart(event.target.value)}
            />
            <Field
              label="To page"
              type="number"
              min={1}
              max={pages}
              value={end}
              onChange={(event) => setEnd(event.target.value)}
            />
          </div>
        </>
      ) : sheets.length ? (
        <>
          <label className="block space-y-2 text-sm font-medium">
            Sheet
            <select
              className="field"
              value={sheet}
              onChange={(event) => {
                setSheet(event.target.value);
                setRange("A1:A1");
              }}
            >
              {sheets.map((item) => (
                <option key={item.name} value={item.name}>
                  {item.name}
                </option>
              ))}
            </select>
          </label>
          <Field
            label="Cell range"
            value={range}
            onChange={(event) => setRange(event.target.value)}
          />
          <p className="secondary-text text-sm">
            {selectedSheet?.rows} rows · {selectedSheet?.columns} columns
          </p>
        </>
      ) : (
        <p className="secondary-text text-sm">Entire validated file.</p>
      )}
      <Feedback error>{error}</Feedback>
      <div className="flex flex-wrap justify-end gap-2">
        <button type="button" className="control" onClick={close}>
          Cancel
        </button>
        <button
          type="button"
          className="control"
          data-variant="primary"
          onClick={apply}
        >
          Save scope
        </button>
      </div>
    </>
  );
}

export function DraftAttachments({
  files,
  limits,
  change,
  remove,
  busy,
}: {
  files: DraftFile[];
  limits: AttachmentLimits;
  change: (key: string, scope: FileSelection) => void;
  remove: (item: DraftFile) => void;
  busy: boolean;
}) {
  if (!files.length) return null;
  return (
    <ul className="space-y-2" aria-label="Draft attachments">
      {files.map((item) => (
        <li
          key={item.key}
          className="rounded-lg border shell-divider p-2 flex flex-col gap-2 sm:flex-row sm:items-center"
        >
          <div className="min-w-0 flex-1">
            <p className="font-medium text-sm wrap-anywhere">{item.name}</p>
            <p className="secondary-text text-xs wrap-anywhere">
              {item.file
                ? `${item.file.format?.toUpperCase()} · ${sizeLabel(item.file.size_bytes)} · ${scopeLabel(item.selection)}`
                : ""}
            </p>
            {item.error ? (
              <p role="alert" className="text-[var(--error)] text-sm">
                {item.error}
              </p>
            ) : (
              <p role="status" className="secondary-text text-xs">
                {item.file
                  ? item.selection
                    ? "Ready"
                    : "Select scope"
                  : "Uploading and checking…"}
              </p>
            )}
          </div>
          <div className="flex flex-wrap gap-2">
            {item.file && (
              <Dialog
                title="File details"
                trigger="Details"
                triggerLabel={`Details for ${item.name}`}
                disabled={busy}
              >
                {(close) => (
                  <ScopeEditor
                    file={item.file!}
                    selection={item.selection}
                    limits={limits}
                    close={close}
                    save={(scope) => change(item.key, scope)}
                  />
                )}
              </Dialog>
            )}
            <button
              type="button"
              className="control"
              aria-label={`Remove ${item.name}`}
              disabled={busy}
              onClick={() => remove(item)}
            >
              Remove
            </button>
          </div>
        </li>
      ))}
    </ul>
  );
}

export function SentAttachment({
  file,
  remove,
  busy,
  refresh,
}: {
  file: Attachment;
  remove: (id: string) => Promise<void>;
  busy: boolean;
  refresh: () => Promise<void>;
}) {
  const action = useAction();
  if (file.state === "unavailable")
    return (
      <p className="rounded-lg border shell-divider p-2 secondary-text text-sm">
        File expired or deleted. Re-attach a file to ask again.
      </p>
    );
  return (
    <div className="rounded-lg border shell-divider p-2 flex flex-wrap items-center gap-2">
      <div className="flex-1 min-w-0 basis-36">
        <p className="text-sm font-medium wrap-anywhere">
          {file.label || file.filename}
        </p>
        <p className="secondary-text text-xs wrap-anywhere">
          {scopeLabel(file.selection)} · {sizeLabel(file.size_bytes)} ·{" "}
          {file.scope === "library" ? "Saved to Library" : "Chat-only"}
        </p>
      </div>
      {file.scope === "chat" && (
        <PromoteFile file={file} disabled={busy} done={refresh} />
      )}
      <Dialog
        title="Delete file?"
        trigger="Delete file"
        triggerLabel={`Delete ${file.filename}`}
        disabled={busy}
      >
        {(close) => (
          <>
            <p className="wrap-anywhere">
              Delete “{file.filename}”? The file and affected AI replies will
              become unavailable.
            </p>
            <Feedback error>{action.error}</Feedback>
            <div className="flex flex-wrap justify-end gap-2">
              <button type="button" className="control" onClick={close}>
                Cancel
              </button>
              <button
                type="button"
                className="control"
                data-variant="danger"
                disabled={action.busy}
                onClick={() =>
                  void action.run(async () => {
                    await remove(file.id);
                    close();
                  })
                }
              >
                Delete file
              </button>
            </div>
          </>
        )}
      </Dialog>
    </div>
  );
}

export function PromoteFile({
  file,
  disabled,
  done,
}: {
  file: Attachment;
  disabled?: boolean;
  done: () => Promise<void>;
}) {
  const account = useAccount(true);
  return (
    <Dialog
      title="Save to Library?"
      trigger="Save to Library"
      disabled={disabled}
      triggerLabel={`Save to Library ${file.filename}`}
    >
      {(close) => (
        <PromoteForm
          file={file}
          close={close}
          save={async () => {
            if (!account.data?.csrf) throw new Error("Sign in to continue.");
            await promoteAttachment(account.data.csrf, file.id);
            await done();
          }}
        />
      )}
    </Dialog>
  );
}

function PromoteForm({
  file,
  close,
  save,
}: {
  file: Attachment;
  close: () => void;
  save: () => Promise<void>;
}) {
  const action = useAction();
  return (
    <div className="space-y-3">
      <p className="wrap-anywhere">
        Save “{file.filename}” for reuse across conversations. It remains until
        you delete it, within your existing storage limit.
      </p>
      <Feedback error>{action.error}</Feedback>
      <div className="flex flex-wrap justify-end gap-2">
        <button className="control" onClick={close}>
          Cancel
        </button>
        <button
          className="control"
          data-variant="primary"
          disabled={action.busy}
          onClick={() =>
            void action.run(async () => {
              await save();
              close();
            })
          }
        >
          Save to Library
        </button>
      </div>
    </div>
  );
}

export function LibraryFilePicker({
  files,
  limits,
  close,
  attach,
}: {
  files: DraftFile[];
  limits: AttachmentLimits;
  close: () => void;
  attach: (files: Attachment[]) => void;
}) {
  const scope = useAccount(true).data?.session_scope;
  const query = useQuery({
    queryKey: ["account", "library", scope, "file-picker"],
    queryFn: ({ signal }) => readFiles(signal),
    gcTime: 0,
    refetchOnMount: "always",
  });
  const [search, setSearch] = useState("");
  const [chosen, setChosen] = useState<string[]>([]);
  const existing = new Set(files.map((row) => row.file?.id));
  const eligible = query.data?.enabled
    ? query.data.items.filter(
        (row) =>
          row.scope === "library" &&
          row.state === "ready" &&
          !existing.has(row.id),
      )
    : [];
  const selected = eligible.filter((row) => chosen.includes(row.id));
  const usedBytes =
    files.reduce((sum, row) => sum + (row.file?.size_bytes ?? 0), 0) +
    selected.reduce((sum, row) => sum + (row.size_bytes ?? 0), 0);
  return (
    <div className="space-y-3">
      <Field
        label="Search Library files"
        value={search}
        onChange={(event) => setSearch(event.target.value)}
        maxLength={100}
      />
      <p role="status" className="secondary-text text-sm">
        {files.length + selected.length} of {limits.max_files} files ·{" "}
        {sizeLabel(usedBytes)} of {sizeLabel(limits.max_total_bytes)}
      </p>
      {query.isPending || query.isFetching ? (
        <p role="status">Checking Library files…</p>
      ) : query.isError ? (
        <Feedback error>Could not load Library files.</Feedback>
      ) : !eligible.length ? (
        <p>No eligible saved Library files.</p>
      ) : (
        <fieldset className="space-y-2 max-h-64 overflow-y-auto">
          <legend className="sr-only">Files to attach</legend>
          {eligible
            .filter((row) =>
              `${row.label ?? ""} ${row.filename ?? ""}`
                .toLowerCase()
                .includes(search.toLowerCase()),
            )
            .map((row) => (
              <label
                key={row.id}
                className="flex gap-3 items-center rounded-lg border shell-divider p-3 min-h-11"
              >
                <input
                  type="checkbox"
                  checked={chosen.includes(row.id)}
                  onChange={(event) =>
                    setChosen((prior) =>
                      event.target.checked
                        ? [...prior, row.id]
                        : prior.filter((id) => id !== row.id),
                    )
                  }
                  disabled={
                    !chosen.includes(row.id) &&
                    (files.length + selected.length >= limits.max_files ||
                      usedBytes + (row.size_bytes ?? 0) >
                        limits.max_total_bytes)
                  }
                />
                <span className="min-w-0 wrap-anywhere">
                  {row.label || row.filename}
                  <span className="block secondary-text text-xs">
                    {row.format?.toUpperCase()} · {sizeLabel(row.size_bytes)}
                  </span>
                </span>
              </label>
            ))}
        </fieldset>
      )}
      <div className="flex flex-wrap justify-end gap-2">
        <button className="control" onClick={close}>
          Cancel
        </button>
        <button
          className="control"
          data-variant="primary"
          disabled={
            !selected.length ||
            query.isFetching ||
            query.isError ||
            files.length + selected.length > limits.max_files ||
            usedBytes > limits.max_total_bytes
          }
          onClick={() => {
            attach(selected);
            close();
          }}
        >
          Attach selected
        </button>
      </div>
    </div>
  );
}
