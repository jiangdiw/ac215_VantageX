"use client";

import { BookText, Check, ChevronDown, Lock } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { cx } from "@/components/ui";
import type { Material } from "@/lib/materials-contract";

/**
 * Which sources a draft may cite. No selection = all publishable sources (the API default);
 * internal sources are listed but can't be selected: they never reach the drafting model.
 */
export function SourcesPicker({
  materials,
  selected,
  onChange,
}: {
  materials: Material[] | null;
  selected: string[];
  onChange: (ids: string[]) => void;
}) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !box.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", close);
    };
  }, [open]);

  const publishable = materials?.filter((m) => m.permission === "publishable") ?? [];
  const internal = materials?.filter((m) => m.permission === "internal") ?? [];

  if (materials && publishable.length === 0) {
    return (
      <Link
        href="/library"
        className="inline-flex h-9 items-center gap-2 rounded-control px-3 text-[13px] text-muted hover:bg-surface-2 hover:text-fg"
        title="Drafts can only state facts from your idea until you add sources"
      >
        <BookText className="size-4" /> Add sources to cite
      </Link>
    );
  }

  const label = !materials
    ? "Sources"
    : selected.length === 0
      ? `All sources · ${publishable.length}`
      : `${selected.length} of ${publishable.length} sources`;
  const toggle = (id: string) => onChange(selected.includes(id) ? selected.filter((x) => x !== id) : [...selected, id]);

  return (
    <div ref={box} className="relative">
      <button
        type="button"
        aria-haspopup="true"
        aria-expanded={open}
        disabled={!materials}
        onClick={() => setOpen((o) => !o)}
        className="inline-flex h-9 items-center gap-2 rounded-control border border-line bg-surface-2 px-3 text-[13px] text-muted hover:border-line-strong hover:text-fg disabled:opacity-50"
      >
        <BookText className="size-4" />
        {label}
        <ChevronDown className="size-3.5" />
      </button>
      {open && (
        <div className="absolute bottom-full left-0 z-30 mb-2 w-80 rounded-xl border border-line-strong bg-surface-2 p-2 shadow-pop">
          <p className="px-2 pt-1 pb-2 text-xs text-subtle">Drafts cite passages from these sources.</p>
          <button
            type="button"
            onClick={() => onChange([])}
            className="flex w-full items-center gap-2.5 rounded-lg px-2 py-2 text-left text-sm hover:bg-surface-3"
          >
            <span className={cx("flex size-4 items-center justify-center rounded border", selected.length === 0 ? "border-accent bg-accent text-bg" : "border-line-strong")}>
              {selected.length === 0 && <Check className="size-3" strokeWidth={3} />}
            </span>
            All publishable sources
          </button>
          <div className="my-1 border-t border-line" />
          {publishable.map((m) => (
            <button
              key={m.material_id}
              type="button"
              onClick={() => toggle(m.material_id)}
              className="flex w-full items-center gap-2.5 rounded-lg px-2 py-2 text-left text-sm hover:bg-surface-3"
            >
              <span
                className={cx(
                  "flex size-4 shrink-0 items-center justify-center rounded border",
                  selected.includes(m.material_id) ? "border-accent bg-accent text-bg" : "border-line-strong",
                )}
              >
                {selected.includes(m.material_id) && <Check className="size-3" strokeWidth={3} />}
              </span>
              <span className="truncate">{m.title}</span>
            </button>
          ))}
          {internal.map((m) => (
            <div
              key={m.material_id}
              className="flex items-center gap-2.5 px-2 py-2 text-sm text-subtle"
              title="Internal sources never reach the drafting model"
            >
              <Lock className="size-4 shrink-0" />
              <span className="truncate">{m.title}</span>
              <span className="ml-auto text-[11px]">internal</span>
            </div>
          ))}
          <div className="mt-1 border-t border-line pt-1">
            <Link href="/library" className="block rounded-lg px-2 py-2 text-[13px] text-muted hover:bg-surface-3 hover:text-fg">
              Manage sources
            </Link>
          </div>
        </div>
      )}
    </div>
  );
}
