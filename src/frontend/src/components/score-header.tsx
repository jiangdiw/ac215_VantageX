import { Tooltip } from "./tooltip";

/** What the trend score means, shown wherever the score appears. */
export const SCORE_HELP =
  "Trend score from our trend model (0 to 1): how likely the name is to keep getting attention in the coming weeks, compared with the other names. Use it to rank names; it is not a probability.";

/** Width of the "Draft" link in trend lists, so the header lines up with the score column. */
export const DRAFT_LINK_WIDTH = "w-[68px]";

/**
 * Column header for trend lists: "Name" on the left, "Trend score" (with the explanation on hover) over the score
 * column, and an empty slot over the Draft links when the list has them.
 */
export function ScoreHeader({ indent = "", withDraft = false }: { indent?: string; withDraft?: boolean }) {
  return (
    <div className="mt-4 flex items-center gap-3 border-b border-line pb-1.5 text-[11px] font-medium tracking-wide text-subtle uppercase">
      <span className={`flex-1 ${indent}`}>Name</span>
      <Tooltip align="end" content={SCORE_HELP}>
        Trend score
      </Tooltip>
      {withDraft && <span className={`${DRAFT_LINK_WIDTH} shrink-0`} aria-hidden />}
    </div>
  );
}
