// Revision comparison helpers, free of React so they can be tested with node --test.

export type CompareClass = "unchanged" | "changed" | "added" | "removed";
export type CompareFilter = "all" | CompareClass;

export const COMPARE_FILTERS: CompareFilter[] = ["all", "changed", "added", "removed", "unchanged"];

export interface WordOp {
  op: "equal" | "delete" | "insert" | "replace";
  old: string;
  new: string;
}

/** A piece of a quote, and whether it differs from the other revision. */
export interface DiffPiece {
  text: string;
  changed: boolean;
}

/** The old and the new quote as pieces, from a word-level diff. */
export function diffSides(ops: WordOp[]): { old: DiffPiece[]; new: DiffPiece[] } {
  const old: DiffPiece[] = [];
  const next: DiffPiece[] = [];
  const push = (side: DiffPiece[], text: string, changed: boolean) => {
    if (!text) return;
    const last = side[side.length - 1];
    if (last && last.changed === changed) last.text += ` ${text}`;
    else side.push({ text: side.length ? ` ${text}` : text, changed });
  };
  for (const op of ops) {
    if (op.op === "equal") {
      push(old, op.old, false);
      push(next, op.new, false);
    } else {
      push(old, op.old, true);
      push(next, op.new, true);
    }
  }
  return { old, new: next };
}

export function filterCompare<T extends { class: CompareClass }>(rows: T[], filter: CompareFilter): T[] {
  return filter === "all" ? rows : rows.filter((row) => row.class === filter);
}

export function countCompare(rows: { class: CompareClass }[]): Record<CompareFilter, number> {
  const counts: Record<CompareFilter, number> = { all: 0, unchanged: 0, changed: 0, added: 0, removed: 0 };
  for (const row of rows) {
    counts.all += 1;
    counts[row.class] += 1;
  }
  return counts;
}
