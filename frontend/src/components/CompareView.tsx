import { useState } from "react";
import { useTranslation } from "react-i18next";

import { compareExportUrl, type CompareResult, type CompareRow, type CompareSide, type DocumentInfo } from "../api";
import {
  COMPARE_FILTERS,
  countCompare,
  diffSides,
  filterCompare,
  type CompareFilter,
  type DiffPiece,
} from "../compare";

interface CompareViewProps {
  result: CompareResult;
  oldDoc: DocumentInfo;
  newDoc: DocumentInfo;
  onOpenPage: (doc: DocumentInfo, page: number, highlight?: string | null) => void;
}

/** Older revision on the left, newer on the right, rows aligned by match. */
export function CompareView({ result, oldDoc, newDoc, onOpenPage }: CompareViewProps) {
  const { t } = useTranslation();
  const [filter, setFilter] = useState<CompareFilter>("all");
  const counts = countCompare(result.rows);
  const rows = filterCompare(result.rows, filter);

  return (
    <div className="compare">
      <div className="requirements-summary">
        <p>
          <strong>{t("requirements.compare.summary", { ...counts })}</strong>
          {result.carried_over > 0 && (
            <span className="muted"> · {t("requirements.compare.carried", { count: result.carried_over })}</span>
          )}
        </p>
        <p className="downloads">
          <span>{t("requirements.download")}:</span>
          <a href={compareExportUrl(result.old_document_id, result.new_document_id, "csv")} download>
            {t("requirements.csv")}
          </a>
          <a href={compareExportUrl(result.old_document_id, result.new_document_id, "xlsx")} download>
            {t("requirements.excel")}
          </a>
        </p>
      </div>
      <div className="review-filters" role="group" aria-label={t("requirements.compare.filterLabel")}>
        {COMPARE_FILTERS.map((value) => (
          <button
            key={value}
            type="button"
            className="filter-chip"
            aria-pressed={filter === value}
            onClick={() => setFilter(value)}
          >
            {t(`requirements.compare.classes.${value}`)} <span className="filter-count">{counts[value]}</span>
          </button>
        ))}
      </div>
      <div className="table-scroll">
        {rows.length === 0 ? (
          <p className="muted state-box">{t("requirements.review.emptyFilter")}</p>
        ) : (
          <table className="compare-table">
            <colgroup>
              <col className="col-side" />
              <col className="col-class" />
              <col className="col-side" />
            </colgroup>
            <thead>
              <tr>
                <th scope="col">
                  {t("requirements.compare.older")}: {result.old_filename}
                </th>
                <th scope="col">{t("requirements.compare.change")}</th>
                <th scope="col">
                  {t("requirements.compare.newer")}: {result.new_filename}
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <CompareLine
                  key={`${row.old?.id ?? "x"}-${row.new?.id ?? "x"}`}
                  row={row}
                  oldDoc={oldDoc}
                  newDoc={newDoc}
                  onOpenPage={onOpenPage}
                />
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}

function CompareLine({
  row,
  oldDoc,
  newDoc,
  onOpenPage,
}: {
  row: CompareRow;
  oldDoc: DocumentInfo;
  newDoc: DocumentInfo;
  onOpenPage: (doc: DocumentInfo, page: number, highlight?: string | null) => void;
}) {
  const { t } = useTranslation();
  const sides = row.class === "changed" ? diffSides(row.words) : null;
  return (
    <tr className={`compare-row compare-${row.class}`}>
      <td className="cell-old" data-label={t("requirements.compare.older")}>
        <SideCell side={row.old} pieces={sides?.old} doc={oldDoc} removed onOpenPage={onOpenPage} />
      </td>
      <td className="cell-class" data-label={t("requirements.compare.change")}>
        <span className={`compare-tag compare-tag-${row.class}`}>{t(`requirements.compare.classes.${row.class}`)}</span>
        {row.changes.length > 0 && (
          <span className="compare-kinds">
            {row.changes
              .map((change) => t(`requirements.compare.changes.${change}`, { defaultValue: change }))
              .join(", ")}
          </span>
        )}
        {row.values.length > 0 && (
          <ul className="value-changes">
            {row.values.map((value, index) => (
              <li key={index}>
                {value.old ? <del className="diff-del">{value.old}</del> : "—"} →{" "}
                {value.new ? <ins className="diff-ins">{value.new}</ins> : "—"}
              </li>
            ))}
          </ul>
        )}
        {row.related_code && (
          <span className="muted compare-related">{t("requirements.compare.related", { code: row.related_code })}</span>
        )}
        {row.carried === "carried" && row.new && (
          <span className="compare-carried">
            {t("requirements.compare.carriedRow", { status: t(`requirements.review.statuses.${row.new.status}`) })}
          </span>
        )}
        {row.carried === "recheck" && row.old && (
          <span className="compare-recheck">
            {t("requirements.compare.recheckRow", {
              status: t(`requirements.review.statuses.${row.old.status}`, { defaultValue: row.old.status }),
            })}
            {row.old.reviewer_note && ` — ${row.old.reviewer_note}`}
          </span>
        )}
      </td>
      <td className="cell-new" data-label={t("requirements.compare.newer")}>
        <SideCell side={row.new} pieces={sides?.new} doc={newDoc} onOpenPage={onOpenPage} />
      </td>
    </tr>
  );
}

function SideCell({
  side,
  pieces,
  doc,
  removed = false,
  onOpenPage,
}: {
  side: CompareSide | null;
  pieces: DiffPiece[] | undefined;
  doc: DocumentInfo;
  removed?: boolean;
  onOpenPage: (doc: DocumentInfo, page: number, highlight?: string | null) => void;
}) {
  const { t } = useTranslation();
  if (!side) return <span className="muted">—</span>;
  const Mark = removed ? "del" : "ins";
  return (
    <>
      <div className="compare-side-head">
        <span className="mono">{side.code}</span>
        <button
          type="button"
          className="highlight-tag"
          aria-label={t("requirements.openPage", { page: side.page })}
          onClick={() => onOpenPage(doc, side.page, side.quote)}
        >
          {t("requirements.pageChip", { page: side.page })}
        </button>
      </div>
      <q className="quote">
        {pieces
          ? pieces.map((piece, index) =>
              piece.changed ? (
                // The space before a changed piece stays outside the mark.
                <span key={index}>
                  {piece.text.startsWith(" ") && " "}
                  <Mark className={removed ? "diff-del" : "diff-ins"}>{piece.text.trimStart()}</Mark>
                </span>
              ) : (
                <span key={index}>{piece.text}</span>
              ),
            )
          : side.quote}
      </q>
    </>
  );
}
