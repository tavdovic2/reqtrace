// Typed client for the reqTrace API. All requests go to /api, which the Vite dev server
// and nginx both forward to the FastAPI backend.

import type { CompareClass, WordOp } from "./compare";
import { askBody } from "./devMode";
import type { ReviewPatch, ReviewStatus } from "./review";

export const API_BASE = "/api";

export interface Drawer {
  id: number;
  name: string;
  is_temporary: boolean;
  created_at: string;
  document_count: number;
}

export type DocumentStatus = "processing" | "ready" | "failed";
export type ExtractionStatus = "idle" | "running" | "done" | "failed";

export interface DocumentInfo {
  id: number;
  drawer_id: number;
  filename: string;
  page_count: number;
  status: DocumentStatus;
  /** Pages parsed so far while processing; equals page_count once indexing starts. */
  ingest_pages_done: number;
  error: string | null;
  created_at: string;
  expires_at: string | null;
  extraction_status: ExtractionStatus;
}

export interface Source {
  filename: string;
  doc_id: number;
  page: number;
  snippet: string;
  /** The evidence passage exactly as it appears in the page text, if the API found it. */
  highlight: string | null;
  /** Every evidence passage the answer relies on from this page, exactly as in the page text. */
  highlights: string[];
}

export interface AnswerLine {
  text: string;
  /** Indexes into `sources`. */
  sources: number[];
}

export interface RetrievedChunk {
  rank: number;
  filename: string;
  doc_id: number;
  page: number;
  section: string;
  score: number;
  snippet: string;
}

export interface DiscardedClaim {
  statement: string;
  reason: string;
  code: "no_citation" | "number_missing";
  numbers: string[];
}

/** Returned only when the request sets `debug`. */
export interface AskDebug {
  queries: string[];
  retrieved: RetrievedChunk[];
  model_answered: boolean | null;
  discarded: DiscardedClaim[];
}

export interface AskResponse {
  answer: string;
  answered: boolean;
  sources: Source[];
  lines: AnswerLine[];
  debug?: AskDebug | null;
}

export type RequirementKind = "obligation" | "limit";

export interface Requirement {
  id: number;
  /** REQ-### code; stable across re-extraction and never reused. */
  code: string;
  kind: RequirementKind;
  /** Verbatim span of the page text; the primary content of a row. */
  quote: string;
  /** The model's rewording of the quote; empty when removed or when paraphrasing is off. */
  paraphrase: string;
  type: string;
  page: number;
  /** Automatic: the quote was found on the cited page. Not a review decision. */
  verified: boolean;
  /** A person's decision. */
  status: ReviewStatus;
  edited_text: string | null;
  reviewer_note: string | null;
  /** UTC time of the last status decision; null while proposed. */
  reviewed_at: string | null;
  /** A reviewed row that the latest extraction did not find again. */
  not_found: boolean;
  /** The text to use: the edited text, else the paraphrase, else the quote. */
  requirement_text: string;
  /** Quality flags, computed by the API when the row is read. */
  flags: RequirementFlag[];
  /** Set by a revision comparison: the older row whose decision was copied here. */
  carried_from: string | null;
  /** Set by a revision comparison: why this row needs review again. */
  recheck_reason: string | null;
}

export type FlagCode = "vague" | "missing_unit" | "compound";

export interface RequirementFlag {
  code: FlagCode;
  /** "text": the edited text (or the paraphrase); "quote": the verbatim quote. */
  source: "text" | "quote";
  /** English explanation, as in the exports. The UI shows its own translation. */
  explanation: string;
  /** Words that set the flag, as [start, end) spans of the text named by `source`. */
  words: { text: string; start: number; end: number }[];
}

export interface ReviewCounts {
  total: number;
  proposed: number;
  accepted: number;
  rejected: number;
  not_found: number;
  flagged: number;
}

export type ExportScope = "accepted" | "all";

/** One revision's side of a compared row. */
export interface CompareSide {
  id: number;
  code: string;
  kind: RequirementKind;
  type: string;
  page: number;
  quote: string;
  section: string;
  status: string;
  reviewer_note: string | null;
  edited_text: string | null;
}

export interface CompareRow {
  class: CompareClass;
  old: CompareSide | null;
  new: CompareSide | null;
  score: number | null;
  /** value, unit, condition, wording, modality */
  changes: string[];
  values: { old: string | null; new: string | null }[];
  words: WordOp[];
  /** For an added or removed row: the closest row of the other revision (split or merge). */
  related_code: string | null;
  /** carried: the older decision was copied; recheck: changed, needs review again. */
  carried: "carried" | "recheck" | "";
}

export interface CompareResult {
  old_document_id: number;
  old_filename: string;
  new_document_id: number;
  new_filename: string;
  counts: Record<CompareClass, number>;
  carried_over: number;
  rows: CompareRow[];
}

export interface RequirementsTable {
  document_id: number;
  status: ExtractionStatus;
  error: string | null;
  done_chunks: number;
  total_chunks: number;
  rejected: number;
  rejected_quote_not_found: number;
  rejected_not_requirement: number;
  skipped_sections: number;
  paraphrases_removed: number;
  elapsed_seconds: number | null;
  /** How the latest extraction was merged with the rows already there. */
  kept: number;
  added: number;
  no_longer_found: number;
  counts: ReviewCounts;
  requirements: Requirement[];
}

export interface Health {
  api: "ok";
  qdrant: boolean;
  ollama: boolean;
  llm_model: string;
  llm_model_available: boolean;
}

/** An error with the API's own message (FastAPI's `detail`) when there is one. */
export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

function detailMessage(body: unknown): string | null {
  if (!body || typeof body !== "object" || !("detail" in body)) return null;
  const detail = (body as { detail: unknown }).detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail.map((d) => (d && typeof d === "object" && "msg" in d ? String(d.msg) : "")).join("; ");
  }
  return null;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, init);
  } catch {
    throw new ApiError("network", 0);
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new ApiError(detailMessage(body) ?? response.statusText, response.status);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

function json(method: string, body: unknown): RequestInit {
  return { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
}

export const api = {
  health: () => request<Health>("/health"),
  listDrawers: () => request<Drawer[]>("/drawers"),
  createDrawer: (name: string, isTemporary: boolean) =>
    request<Drawer>("/drawers", json("POST", { name, is_temporary: isTemporary })),
  renameDrawer: (id: number, name: string) => request<Drawer>(`/drawers/${id}`, json("PATCH", { name })),
  deleteDrawer: (id: number) => request<void>(`/drawers/${id}`, { method: "DELETE" }),
  listDocuments: (drawerId: number) => request<DocumentInfo[]>(`/drawers/${drawerId}/documents`),
  uploadDocument: (drawerId: number, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<DocumentInfo>(`/drawers/${drawerId}/documents`, { method: "POST", body: form });
  },
  deleteDocument: (id: number) => request<void>(`/documents/${id}`, { method: "DELETE" }),
  // In developer mode the debug details come with every answer: they cost no extra model
  // call, and a "not in the documents" answer can explain itself without asking again.
  ask: (question: string, drawerId: number | null, devMode: boolean) =>
    request<AskResponse>("/ask", json("POST", askBody(question, drawerId, devMode))),
  startExtraction: (docId: number) =>
    request<RequirementsTable>(`/documents/${docId}/requirements`, { method: "POST" }),
  getRequirements: (docId: number) => request<RequirementsTable>(`/documents/${docId}/requirements`),
  updateRequirement: (id: number, patch: ReviewPatch) =>
    request<Requirement>(`/requirements/${id}`, json("PATCH", patch)),
  compare: (oldDocumentId: number, newDocumentId: number) =>
    request<CompareResult>(
      "/compare",
      json("POST", { old_document_id: oldDocumentId, new_document_id: newDocumentId, carry_over: true }),
    ),
  reviewRequirements: (docId: number, ids: number[], status: ReviewStatus) =>
    request<RequirementsTable>(`/documents/${docId}/requirements/review`, json("POST", { ids, status })),
};

export const fileUrl = (docId: number) => `${API_BASE}/documents/${docId}/file`;
export const exportUrl = (
  docId: number,
  format: "csv" | "xlsx" | "reqif" | "reqifz",
  scope: ExportScope = "accepted",
) => `${API_BASE}/documents/${docId}/requirements?format=${format}&scope=${scope}`;

export const compareExportUrl = (oldId: number, newId: number, format: "csv" | "xlsx") =>
  `${API_BASE}/compare/${oldId}/${newId}?format=${format}`;
