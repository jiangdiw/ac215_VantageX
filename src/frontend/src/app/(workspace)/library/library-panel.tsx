"use client";

import { FileText, Link2, Lock, NotebookPen, PenLine, Plus, ShieldCheck, Trash2, Upload, X } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { Badge, Button, Card, EmptyState, Input, Label, Segmented, Skeleton, Spinner, Textarea, cx } from "@/components/ui";
import {
  ACCEPT,
  MAX_SOURCE_CHARS,
  MAX_UPLOAD_BYTES,
  isSupportedFile,
  type Material,
  type MaterialList,
  type Permission,
} from "@/lib/materials-contract";

const PERMISSIONS: Array<{ value: Permission; label: string; body: string }> = [
  { value: "publishable", label: "Publishable", body: "Drafts may state facts from it and cite it." },
  { value: "internal", label: "Internal", body: "Kept private. Never sent to the drafting model." },
];

function size(bytes: number): string {
  return bytes > 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

function day(iso: string | null): string {
  return iso ? new Date(iso).toLocaleDateString("en-US", { month: "short", day: "numeric" }) : "Earlier";
}

async function readError(res: Response): Promise<string> {
  const body = await res.json().catch(() => ({}));
  return body.error ?? `Request failed (${res.status})`;
}

function AddSource({ onAdded, onCancel }: { onAdded: (m: Material) => void; onCancel: () => void }) {
  const [mode, setMode] = useState<"file" | "link" | "note">("file");
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [note, setNote] = useState("");
  const [link, setLink] = useState("");
  const [permission, setPermission] = useState<Permission>("publishable");
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const picker = useRef<HTMLInputElement>(null);

  function choose(f: File | undefined) {
    setError(null);
    if (!f) return;
    if (!isSupportedFile(f.name)) return setError("Only PDF files are supported.");
    if (f.size > MAX_UPLOAD_BYTES) return setError("Files can be up to 20 MB.");
    setFile(f);
    if (!title) setTitle(f.name.replace(/\.[^.]+$/, ""));
  }

  async function submit() {
    setBusy(true);
    setError(null);
    const form = new FormData();
    if (mode === "file" && file) form.set("file", file);
    if (mode === "link") form.set("url", link.trim());
    if (mode === "note") form.set("note", note);
    form.set("title", title);
    form.set("permission", permission);
    try {
      const res = await fetch("/api/materials", { method: "POST", body: form });
      if (!res.ok) throw new Error(await readError(res));
      onAdded((await res.json()) as Material);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const ready =
    mode === "file"
      ? Boolean(file)
      : mode === "link"
        ? /^https:\/\/\S+\.\S+/i.test(link.trim())
        : note.trim().length > 0 && note.length <= MAX_SOURCE_CHARS && title.trim().length > 0;
  return (
    <Card className="vx-rise p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="font-medium">Add a source</h2>
        <div className="flex items-center gap-2">
          <Segmented
            label="Source type"
            value={mode}
            onChange={setMode}
            options={[
              { value: "file", label: "Upload PDF" },
              { value: "link", label: "Paste a link" },
              { value: "note", label: "Write a note" },
            ]}
          />
          <Button variant="ghost" size="sm" aria-label="Close" onClick={onCancel}>
            <X className="size-4" />
          </Button>
        </div>
      </div>

      <div className="mt-4 grid gap-5 lg:grid-cols-[minmax(0,1fr)_280px]">
        <div className="space-y-4">
          {mode === "file" ? (
            <label
              onDragOver={(e) => {
                e.preventDefault();
                setDragging(true);
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragging(false);
                choose(e.dataTransfer.files[0]);
              }}
              className={cx(
                "flex cursor-pointer flex-col items-center justify-center rounded-xl border border-dashed px-6 py-9 text-center transition-colors",
                dragging ? "border-accent/60 bg-accent/5" : "border-line-strong bg-surface-2/40 hover:bg-surface-2/70",
              )}
            >
              <input
                ref={picker}
                type="file"
                accept={ACCEPT}
                className="sr-only"
                onChange={(e) => choose(e.target.files?.[0])}
              />
              {file ? (
                <>
                  <FileText className="size-6 text-accent" strokeWidth={1.5} />
                  <p className="mt-3 text-sm font-medium">{file.name}</p>
                  <p className="mt-1 text-xs text-subtle">{size(file.size)} · click to choose another file</p>
                </>
              ) : (
                <>
                  <Upload className="size-6 text-subtle" strokeWidth={1.5} />
                  <p className="mt-3 text-sm font-medium">Drop a paper here, or click to browse</p>
                  <p className="mt-1 text-xs text-subtle">PDF only · up to 20 MB · PDFs need a text layer</p>
                </>
              )}
            </label>
          ) : mode === "link" ? (
            <div className="space-y-1.5">
              <Label htmlFor="paper-link">Paper link</Label>
              <div className="relative">
                <Link2 className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-subtle" />
                <Input
                  id="paper-link"
                  type="url"
                  inputMode="url"
                  autoComplete="off"
                  className="pl-9"
                  value={link}
                  onChange={(e) => setLink(e.target.value)}
                  placeholder="https://arxiv.org/abs/2401.01234"
                />
              </div>
              <p className="text-xs text-subtle">
                An https link to a PDF. arXiv and OpenReview paper pages work too. We download the PDF once, keep its
                text for your drafts, and don&apos;t keep the file. Pages behind a login can&apos;t be fetched; upload
                those instead.
              </p>
            </div>
          ) : (
            <div className="space-y-1.5">
              <Label htmlFor="note">Note</Label>
              <Textarea
                id="note"
                rows={7}
                value={note}
                onChange={(e) => setNote(e.target.value)}
                placeholder="Results, numbers, context the drafts can rely on. e.g. The judge agreed with human raters on 5 of 8 task families; the gap is largest on code review."
              />
              <p className={cx("text-xs", note.length > MAX_SOURCE_CHARS ? "text-danger" : "text-subtle")}>
                {note.length.toLocaleString("en-US")} / {MAX_SOURCE_CHARS.toLocaleString("en-US")} characters
              </p>
            </div>
          )}
          <div className="space-y-1.5">
            <Label htmlFor="title">Title</Label>
            <Input
              id="title"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder={mode === "note" ? "e.g. Judge agreement results" : mode === "link" ? "Defaults to the paper id in the link" : "Defaults to the file name"}
              maxLength={200}
            />
          </div>
        </div>

        <fieldset className="space-y-2">
          <legend className="mb-1.5 text-[13px] font-medium text-muted">Use in drafts</legend>
          {PERMISSIONS.map((p) => (
            <label
              key={p.value}
              className={cx(
                "flex cursor-pointer gap-3 rounded-xl border p-3 transition-colors",
                permission === p.value ? "border-accent/50 bg-accent/5" : "border-line hover:border-line-strong",
              )}
            >
              <input
                type="radio"
                name="permission"
                value={p.value}
                checked={permission === p.value}
                onChange={() => setPermission(p.value)}
                className="mt-1 accent-[var(--vx-accent)]"
              />
              <span>
                <span className="block text-sm font-medium">{p.label}</span>
                <span className="block text-xs text-muted">{p.body}</span>
              </span>
            </label>
          ))}
        </fieldset>
      </div>

      {error && (
        <p role="alert" className="mt-4 text-sm text-danger">
          {error}
        </p>
      )}
      <div className="mt-5 flex items-center justify-end gap-2 border-t border-line pt-4">
        <span className="mr-auto text-xs text-subtle">
          {busy ? (mode === "link" ? "Downloading the PDF and reading its text… up to a minute." : mode === "file" ? "Reading the PDF's text… large files take a few seconds." : "Saving…") : "Only you can see your sources."}
        </span>
        <Button variant="ghost" onClick={onCancel} disabled={busy}>
          Cancel
        </Button>
        <Button variant="primary" onClick={submit} disabled={!ready || busy}>
          {busy ? <Spinner /> : <Plus className="size-4" />} Add to library
        </Button>
      </div>
    </Card>
  );
}

function MaterialRow({
  m,
  readOnly,
  onChange,
  onDelete,
}: {
  m: Material;
  readOnly: boolean;
  onChange: (m: Material) => void;
  onDelete: (id: string) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const Icon = m.kind === "text" ? NotebookPen : FileText;

  async function act(fn: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await fn();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const setPermission = (permission: Permission) =>
    act(async () => {
      const res = await fetch(`/api/materials/${m.material_id}`, {
        method: "PATCH",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ permission }),
      });
      if (!res.ok) throw new Error(await readError(res));
      onChange((await res.json()) as Material);
    });

  const remove = () =>
    act(async () => {
      const res = await fetch(`/api/materials/${m.material_id}`, { method: "DELETE" });
      if (!res.ok) throw new Error(await readError(res));
      onDelete(m.material_id);
    });

  return (
    <Card className={cx("p-4 transition-opacity", busy && "opacity-60")}>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-3">
        <span className="flex size-10 shrink-0 items-center justify-center rounded-xl border border-line bg-surface-2 text-muted">
          <Icon className="size-[18px]" strokeWidth={1.75} />
        </span>
        <div className="min-w-0 flex-1">
          <p className="truncate font-medium">{m.title}</p>
          <p className="mt-0.5 truncate text-xs text-subtle">
            {m.kind === "text" ? "Note" : m.source} ·{" "}
            {m.pages && m.kind === "pdf" ? `${m.pages} page${m.pages === 1 ? "" : "s"} · ` : ""}
            {m.chars.toLocaleString("en-US")} characters
            {m.truncated ? ` (cut at ${MAX_SOURCE_CHARS.toLocaleString("en-US")})` : ""} · added {day(m.added_at)}
          </p>
        </div>
        {readOnly ? (
          <Badge tone={m.permission === "publishable" ? "success" : "neutral"}>
            {m.permission === "publishable" ? "Publishable" : "Internal"}
          </Badge>
        ) : (
          <Segmented
            label={`Use of ${m.title}`}
            value={m.permission}
            onChange={setPermission}
            options={[
              { value: "publishable", label: <span className="inline-flex items-center gap-1.5"><ShieldCheck className="size-3.5" /> Publishable</span> },
              { value: "internal", label: <span className="inline-flex items-center gap-1.5"><Lock className="size-3.5" /> Internal</span> },
            ]}
          />
        )}
        <div className="flex items-center gap-1">
          {m.permission === "publishable" && (
            <Link
              href={`/ideas?source=${m.material_id}`}
              className="inline-flex h-8 items-center gap-1.5 rounded-control px-3 text-[13px] text-muted hover:bg-surface-2 hover:text-fg"
            >
              <PenLine className="size-3.5" /> Draft from this
            </Link>
          )}
          {!readOnly &&
            (confirming ? (
              <>
                <Button size="sm" variant="danger" onClick={remove} disabled={busy}>
                  Delete
                </Button>
                <Button size="sm" variant="ghost" onClick={() => setConfirming(false)}>
                  Keep
                </Button>
              </>
            ) : (
              <Button size="sm" variant="ghost" aria-label={`Delete ${m.title}`} onClick={() => setConfirming(true)}>
                <Trash2 className="size-4" />
              </Button>
            ))}
        </div>
      </div>
      {error && (
        <p role="alert" className="mt-3 text-sm text-danger">
          {error}
        </p>
      )}
    </Card>
  );
}

export function LibraryPanel() {
  const [list, setList] = useState<MaterialList | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);

  useEffect(() => {
    fetch("/api/materials")
      .then(async (res) => (res.ok ? setList((await res.json()) as MaterialList) : setError(await readError(res))))
      .catch((err: Error) => setError(err.message));
  }, []);

  const update = (fn: (ms: Material[]) => Material[]) => setList((l) => (l ? { ...l, materials: fn(l.materials) } : l));
  const readOnly = list?.read_only ?? true;
  const publishable = list?.materials.filter((m) => m.permission === "publishable").length ?? 0;

  return (
    <div className="grid grid-cols-1 gap-6 xl:grid-cols-[minmax(0,1fr)_300px]">
      <div className="min-w-0 space-y-4">
        {error && (
          <Card role="alert" className="border-danger/40 p-4 text-sm text-danger">
            {error}
          </Card>
        )}
        {list && readOnly && (
          <Card className="flex items-start gap-3 p-4 text-sm text-muted">
            <Lock className="mt-0.5 size-4 shrink-0" />
            The demo workspace is shared and read-only. Sign in with your own account to add sources.
          </Card>
        )}
        {!readOnly && !adding && (
          <div className="flex justify-end">
            <Button variant="primary" onClick={() => setAdding(true)}>
              <Plus className="size-4" /> Add source
            </Button>
          </div>
        )}
        {adding && (
          <AddSource
            onCancel={() => setAdding(false)}
            onAdded={(m) => {
              update((ms) => [m, ...ms]);
              setAdding(false);
            }}
          />
        )}
        {!list && !error && (
          <div className="space-y-3">
            {[0, 1, 2].map((i) => (
              <Skeleton key={i} className="h-[72px] rounded-card" />
            ))}
          </div>
        )}
        {list && list.materials.length === 0 && !adding && (
          <EmptyState
            icon={<FileText className="size-5" />}
            title="No sources yet"
            body="Add a paper, results or notes. When you draft, VantageX pulls the most relevant passages from your publishable sources and cites them, so drafts state only facts you gave it."
            action={
              !readOnly && (
                <Button variant="primary" onClick={() => setAdding(true)}>
                  <Upload className="size-4" /> Add your first source
                </Button>
              )
            }
          />
        )}
        {list?.materials.map((m) => (
          <MaterialRow
            key={m.material_id}
            m={m}
            readOnly={readOnly}
            onChange={(next) => update((ms) => ms.map((x) => (x.material_id === next.material_id ? next : x)))}
            onDelete={(id) => update((ms) => ms.filter((x) => x.material_id !== id))}
          />
        ))}
      </div>

      <aside className="space-y-4">
        <Card className="p-5">
          <h2 className="text-sm font-medium">How sources are used</h2>
          <ol className="mt-3 space-y-3 text-sm text-muted">
            <li>
              <span className="text-fg">1. Stored privately.</span> We keep the text of your note or PDF (not the file
              itself). Only you can see it.
            </li>
            <li>
              <span className="text-fg">2. Used in drafts.</span> When you draft, the text of the <em>publishable</em>{" "}
              sources you pick goes to Claude, up to {MAX_SOURCE_CHARS.toLocaleString("en-US")} characters in total.
            </li>
            <li>
              <span className="text-fg">3. Internal stays internal.</span> Internal sources never reach the drafting
              model.
            </li>
          </ol>
        </Card>
        {list && (
          <Card className="grid grid-cols-2 gap-4 p-5">
            <div>
              <p className="text-xs text-subtle">Sources</p>
              <p className="mt-1 text-xl font-semibold tabular-nums">{list.materials.length}</p>
            </div>
            <div>
              <p className="text-xs text-subtle">Publishable</p>
              <p className="mt-1 text-xl font-semibold tabular-nums">{publishable}</p>
            </div>
          </Card>
        )}
        <p className="px-1 text-xs leading-relaxed text-subtle">
          Coming next: screenshots (OCR), voice notes, and keeping the original files.
        </p>
      </aside>
    </div>
  );
}
