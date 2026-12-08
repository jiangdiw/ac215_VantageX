"use client";

import { TrendingUp } from "lucide-react";
import { useEffect, useState } from "react";

import { Tooltip } from "@/components/tooltip";
import { Badge, Skeleton } from "@/components/ui";
import { TrendSuggestions, type TrendSuggestion } from "@/lib/trends-contract";

type State = { status: "loading" } | { status: "ready"; data: TrendSuggestions } | { status: "hidden" };

/**
 * "Trending in AI": the trend model's top names. Clicking one starts a post about it.
 * If the trend service is unreachable the row disappears; the rest of the page works as before.
 */
export function TrendingRow({ onPick, disabled }: { onPick: (t: TrendSuggestion) => void; disabled: boolean }) {
  const [state, setState] = useState<State>({ status: "loading" });

  useEffect(() => {
    let active = true;
    fetch("/api/trends")
      .then((res) => (res.ok ? res.json() : Promise.reject(new Error(String(res.status)))))
      .then((json) => TrendSuggestions.parse(json))
      .then((data) => active && setState(data.items.length ? { status: "ready", data } : { status: "hidden" }))
      .catch(() => active && setState({ status: "hidden" }));
    return () => {
      active = false;
    };
  }, []);

  if (state.status === "hidden") return null;
  if (state.status === "loading") return <Skeleton className="h-8 w-2/3 rounded-full" />;

  const { data } = state;
  return (
    <section aria-label="Trending in AI" className="flex flex-wrap items-center gap-2">
      <span className="inline-flex items-center gap-1.5 text-xs font-medium text-muted">
        <TrendingUp className="size-3.5" aria-hidden />
        <Tooltip
          content="Names that just surfaced in AI papers, code and models, ranked by our trend model on how likely they are to keep getting attention. It is a ranking, not a guarantee."
        >
          Trending in AI
        </Tooltip>
      </span>
      {data.items.map((t) => (
        <button
          key={t.name}
          type="button"
          disabled={disabled}
          title={t.reason ? `Ranked high because: ${t.reason}` : undefined}
          onClick={() => onPick(t)}
          className="rounded-full border border-line px-3 py-1 text-xs text-fg transition-colors hover:border-line-strong hover:bg-surface-2 disabled:cursor-not-allowed disabled:opacity-45"
        >
          {t.display}
        </button>
      ))}
      {data.mode === "demo" ? (
        <Badge>Demo data</Badge>
      ) : (
        <span className="text-xs text-subtle">as of {data.as_of_week}</span>
      )}
    </section>
  );
}
