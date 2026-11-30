# reqTrace

[![CI](https://github.com/tavdovic2/reqtrace/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/tavdovic2/reqtrace/actions/workflows/ci.yml?query=branch%3Amain)

> **Status:** work in progress. The core features work and are tested; they are measured on one real datasheet so far (see Evaluation and Roadmap).

reqTrace is a self-hosted assistant for technical documentation such as datasheets,
manuals and standards. It answers questions only from your PDFs and cites the file and
page for every answer. When the documents do not contain the answer, it says so instead
of guessing. It also extracts the obligations and limits from a document into a table
you can export to CSV or Excel. Every row is a verbatim quote found on its page of the
original PDF. Everything runs locally: FastAPI, Qdrant, CPU embeddings and a small LLM in
Ollama sized for a 6 GB GPU.

![reqTrace: filing cabinet, conversation with a cited source, and the cited PDF page](docs/screenshot.png)

## Features

- **Answers with citations.** Hybrid search (dense + BM25, fused with RRF in Qdrant)
  finds the 8 best distinct chunks, at most 2 from one page. The LLM copies evidence from every relevant chunk, decides
  whether it answers the question, and writes the answer as claims that each cite the
  chunks stating them. A claim without a valid citation, or with a number none of its
  chunks contains, is dropped, and the sources are exactly the cited chunks. The answer
  is written in the language of the question (English or Bosnian).
- **Evidence highlighted on the page.** Clicking a source or a requirement's page chip
  opens the PDF page with the evidence passage marked in yellow. If the passage cannot
  be located exactly, the page is shown without a mark.
- **Obligation and limit extraction** (see [What is extracted](#what-is-extracted)).
  1. Each section is read in full, screened or skipped, decided by its whole heading.
     Front and back matter (revision history, contents, legal notices, packaging and
     ordering) and tables of known shapes such as test steps or troubleshooting are
     skipped before any model call. Descriptive sections (features, description,
     detailed description, characteristics, register maps) are screened: only their
     sentences with obligation wording or an instruction go to the model.
  2. Rows of ratings and operating-conditions tables are read directly as limits.
  3. The remaining text goes to the LLM in a few grouped calls. Passive recommendations
     ("A 0.1-µF capacitor is recommended") are also taken by rule, without the model.
  4. Every proposed quote must be found on its page of the PDF's own text layer. The
     stored quote is the exact span of page text, never the model's transcription.
  5. Fixed rules then decide whether the quote is an obligation, a limit or a
     description; descriptions are dropped.
  6. An optional paraphrase is kept only if it is faithful to the quote. When it is
     not, the row keeps the quote and the paraphrase is left empty.

  The summary reports rows saved, quotes not found, descriptions dropped, sections
  skipped and the time taken. Results get codes `REQ-001`, … and export to CSV and XLSX.
- **Human review of requirements** (see [Reviewing requirements](#reviewing-requirements)).
  Every row can be accepted, rejected or edited, with a note. Exports contain only the
  accepted rows by default. Running extraction again keeps these decisions and the
  codes.
- **ReqIF export** (see [Exporting to ReqIF](#exporting-to-reqif)). The table also
  downloads as a ReqIF 1.2 file for requirements tools, with section chapters and stable
  identifiers, validated against the official schema in tests.
- **Revision comparison** (see [Comparing revisions](#comparing-revisions)). The
  requirements of two revisions are matched by content, side by side, as unchanged,
  changed (with the changed values and words), added or removed. Decisions on unchanged
  rows carry over; changed rows are marked for review again.
- **Drawers.** Documents live in drawers. A question can search one drawer, chosen
  documents (API) or the whole cabinet. Temporary drawers delete their documents
  24 hours after upload.
- **Exact pages.** Chunks follow the document structure (sections, and every table as its
  own chunk with its heading path) and never span pages, so citations are exact.
- **No noise in the index.** Repeated page headers and footers, labels from package
  drawings, bare dates, page numbers and part codes are dropped at ingestion, as is text
  that repeats an earlier chunk of the same document. Short text with a value and a unit
  ("VDD 1.8 V") or an instruction ("Ground the pad.") is kept. Documents uploaded before
  this filter existed must be uploaded again for it to apply.
- **Web UI in English and Bosnian.** A filing cabinet, a notepad (conversation and
  requirements) and a viewer that shows the cited PDF page. A "Developer mode" switch
  next to the language buttons (off by default, remembered in the browser) adds a "Why?"
  panel under "not in the documents" answers: the searched phrasings, the retrieved
  chunks with their scores and the discarded claims.
- **Honest failure modes.** Corrupt PDFs, scanned PDFs without text, an empty drawer,
  Qdrant or Ollama being unreachable, and invalid LLM JSON (retried once) each produce a
  clear message.

## What is extracted

reqTrace extracts exactly two kinds of item, and the table shows which one each row is:

- **Obligation**: the designer, implementer or user is told to do or not to do
  something. This covers "shall" and "must" sentences, explicit recommendations ("is
  recommended", "should"), and instructions such as "Use ...", "Avoid ..." or "Place ...",
  also after a short introductory phrase ("Below the summary row, add ...", "Before the
  lecture, read ...") and after a purpose phrase without a comma ("To minimize leakage
  locate the sensor ...", "For best accuracy place ..."). An instruction verb is either
  on a list of common ones or recognised by its form: a base-form verb followed by an
  article or pronoun ("Miniaturize the board", "Extend these layers"). "When a filter
  matches nothing, the empty state says so" stays out: after the comma comes a subject
  with its verb, not an instruction.
- **Limit**: a specified boundary the product must be operated within, with values and
  units. Typically this is a row of an absolute maximum ratings or recommended operating
  conditions table.

**Types.** Every row has one type, decided by keyword and pattern rules; the model's
type is used only when no rule matches. When several rules match, the first type in this
list wins:

| Type | Covers |
|---|---|
| `process` | How the work is done: testing, committing, pushing, submitting, uploading |
| `safety` | Protecting people or equipment: hazards, injury, ESD, damage |
| `layout` | PCB layout and board design, placement of parts, soldering, thermal and exposed pads, copper planes, traces, vias, solder mask, air flow around the board |
| `electrical` | Supply, voltage, current, power, resistors, capacitors, grounding |
| `environmental` | Temperatures the product is exposed to, humidity, vibration, storage, materials |
| `performance` | Speed, timing, accuracy, resolution, response time |
| `interface` | Pins, buses, protocols, addresses, registers, APIs, data formats |
| `functional` | A behaviour, feature or screen to build |
| `other` | None of the above |

So a bypass capacitor placed next to the supply pins is `layout`, a pull-up resistor on
the SDA pin is `electrical`. On TMP117 the PCB rules on pages 34 to 37, typed
`functional` by the model before, are `layout`.

**Timing tables are never limits.** Rows of a timing-requirements or
switching-characteristics table (clock frequency, hold time, rise time) describe bus
behaviour and depend on the bus mode; reqTrace treats all of them the same way and
extracts none of them as limits, even when a row contains "max". A sentence elsewhere
that tells the designer to respect a timing value is still an obligation.

Everything else is deliberately left out. That includes feature lists, overview and
marketing text, typical performance values and graphs, register and bit-field
documentation, footnotes, table headers, revision history, tables of contents, ordering
and packaging information, related documentation, trademarks, legal notices,
troubleshooting tables, test inputs and summaries.

**Obligations inside descriptive sections are still found.** Datasheets put
programming rules ("Do not perform any I2C writes until programming is complete") in
the detailed description and the register map. Those sections are screened: a rule
scan keeps only the sentences with obligation wording or an instruction, the model
sees just those, numbered, and names the ones that are obligations. Each named sentence
then passes the same checks as a quote, and only obligations are accepted from these
sections, never limits. The tables of a descriptive section (parameter tables, register
maps, bit fields) are not read.

**Descriptions of how the device behaves are not extracted, even when they matter.**
"The device acknowledges each data byte" is useful knowledge, but nobody is told to do
anything, so it is not a row in this table. Ask about it in the conversation instead.
A requirement written as a plain present-tense statement ("Each row shows the trail
name") is left out for the same reason.

**Expected behaviour in task lists is not extracted.** Assignments often describe the
result instead of instructing: "The list updates when a chip is pressed", or a table of
inputs and expected outputs. reqTrace leaves both out, for three reasons. No rule can
tell such a sentence from a description: "When a filter matches nothing, the empty
state says so" has the same form, and on a datasheet the same form is "The device
acknowledges each data byte". Deciding it per sentence would hand the decision back to
the model, which is what the fixed rules avoid. And the task that the behaviour belongs
to is normally stated as an instruction next to it ("Create a TrailList screen that
shows all trails"), which is extracted; an input/expected-output table checks that task
rather than adding one. A separate, flagged kind for such sentences would be possible
later, but it would need its own evaluation so that it cannot lower datasheet precision.

## Reviewing requirements

Extraction proposes rows; an engineer decides. Two things are shown for every row and
never mixed:

- **Verified** (the red stamp) is automatic: the quote was found on the cited page.
- **Status** is a person's decision: *proposed* (new), *accepted* or *rejected*. A
  coloured tag and a coloured left margin show it: manila for proposed, green for
  accepted, grey for rejected. A row can be verified and still rejected.

In the Requirements tab each row can be accepted, rejected, reset to proposed, given a
note, or have its requirement text edited. The verbatim quote and the page are never
editable: an edit is stored next to the original text, which stays visible under it as
"Original quote (read-only)". A filter (All, Proposed, Accepted, Rejected, Not found)
and a line of counts sit above the table. Rows can be selected with their checkboxes or
"Select all visible" and accepted or rejected together. Changes show at once; if the
server refuses one, it is undone and an error is shown.

**Keyboard.** Click a row or tab into the table, then: ↑/↓ or K/J move between rows,
A accept, R reject, U reset to proposed, E edit the text, N edit the note, Space select,
Escape cancel an edit, ? show the list of shortcuts. Shortcuts never fire while you
type in a field. The current row has a visible outline, and every decision is announced
to screen readers.

**Running extraction again keeps human work.** New rows are matched to the existing
ones by page and normalised quote text (the normalisation used to verify quotes). A
matched row keeps its `REQ-###` code, status, edited text, note and review time; only its
extraction fields (kind, type, paraphrase) are refreshed. New rows are proposed and get
the next free codes; a code is never reused, even after its row was removed. A row that
a person accepted, rejected, edited or commented on and that the new run does not find
is kept and marked "Not found in latest extraction"; unreviewed rows that are not found
again are removed. The summary shows how many rows were kept, added and no longer found.

**Exports.** "Accepted only" (the default, `?scope=accepted`) contains the accepted rows.
Its "Requirement" column is the edited text where there is one, otherwise the original
text (the paraphrase, else the quote), and it always includes the verbatim quote and the
page. "All rows with status" (`?scope=all`) contains every row and adds the review status,
the reviewer note, the review time (UTC) and whether the latest extraction still found
the row. "Verified (quote on page)" and "Review status" are separate columns. Both
exports have the type, a "Flags" column (codes, comma-separated) and a "Flag details"
column (the English explanations with the words that set each flag).

**Quality flags.** Rules (no model calls) mark wording a reviewer should look at. A
flag never hides, blocks or removes a row.

| Flag | Set by | Not set by |
|---|---|---|
| `vague` | Wording that cannot be verified: "fast", "adequate", "sufficient", "appropriate", "if possible", "as close as possible", "as needed", "minimal", "significant", "usually", "etc." | Names such as "Fast-mode", "Fast-mode Plus", "high-speed mode", register names in capitals |
| `missing_unit` | A number that should carry a unit and does not ("wait at least 2 after power-up") | Counts ("four devices", "8-sample averaging"), references ("Table 7-2", "Section 5.1", "Lab 5"), register bits ("15:12", "CONV[2:0]"), codes ("Rev. D", "SIL 2", "IEC 61508"), ratios and percentages, values whose unit follows a range ("1.8 to 5.5 V") |
| `compound` | Several obligations in one row: two sentences that each state one, or a second instruction or "must" after "and" or ";" | One instruction with a list ("add a header, empty, loading and error states") |

Flags are computed when a row is read, not stored, so a change to the rules applies to
existing rows at once and an edited text is checked as soon as it is saved. Without an
edit the quote is checked (and a paraphrase, if any); with an edit only the edited text
is, so fixing the wording removes the flag. Each flag says which text set it. In the
table, flags are small markers whose explanation opens on hover, keyboard focus or a tap;
the words that set them are underlined in the text, and "Has flags" filters the rows.

## Comparing revisions

A datasheet revision rarely says which requirements changed. In the Requirements tab,
"Compare with…" lines up the extracted requirements of two documents (they may be in
different drawers): the older one on the left, the newer on the right, which one is
older shown above the table with a button to swap them. Every row is *unchanged*,
*changed*, *added* or *removed*; filters show the count of each, changed values and
changed words are highlighted on both sides, and a page chip opens that page with the
quote marked. Both documents must have a finished extraction (otherwise `409`, with
the file name and what to do).

**Matching is by content, never by `REQ-###` code**, because codes are given in
extraction order and say nothing about another document. Two rows are scored 0–100:

| Part | Weight | How |
|---|---|---|
| Quote | 0.70 | Token-sort similarity of the quotes with numbers and units replaced by `#` and cross-references ("Figure 7-1", "Section 8.3") removed, so a changed value still matches. A quote that lies inside a longer one (at least 40 characters) counts as at least 85, and the type and the values of the extra sentences are left out, so a passage quoted one sentence longer is the same row |
| Section | 0.15 | Similarity of the last heading, when both rows have one |
| Values | 0.10 | Overlap of the numbers with their units, when either row has any |
| Type | 0.05 | Same requirement type |

Weights of parts that do not apply are left out and the rest rescaled. A different kind
(obligation, limit, description) subtracts 25. The page only breaks ties (0.01 per page
of distance). Pairs are then assigned one to one, best score first, and a pair below
`COMPARE_MIN_SCORE` (75) is not a match. For limit rows this means the parameter name
and the conditions decide the match, and the values are compared afterwards.

**Classes.** A matched pair whose text is the same apart from spacing, punctuation,
list markers and reference numbers ("I 2C" and "I2C", "–" and "-", "Table 1" and
"Table 7-1") is *unchanged*. Otherwise it is *changed*,
with what changed: *value*, *unit* or *condition* for limits, *wording* or *modality*
("must" → "should") for the rest. Value changes are listed with their units
("1.8 V → 1.7 V") and the quotes are diffed word by word. Unmatched rows are *added* or
*removed*. A split or a merge cannot be a one-to-one match, so it is never hidden: the
pieces left over are added or removed rows that name their closest counterpart ("closest:
REQ-012") when that scores at least `COMPARE_RELATED_SCORE` (60).

**How the thresholds were chosen.** On the synthetic pair in
`tests/compare_fixture.py`, the true pairs score 88–100 and the highest wrong pair that
is not resolved by one-to-one assignment scores 64; 75 lies in the gap, a little closer
to the wrong side, because a changed real row (an added condition, a reworded sentence)
can lose more than the synthetic ones do. On TMP117 Rev B → C (below), matched rows score
76.7–100. The rows that are really new or gone score at most 54 against anything in
the other revision, except the new 1.7 V supply row, which scores 79 against the old
supply row; that row has a slightly better partner (80.6, the same row with the new
temperature condition), which one-to-one assignment takes first, so the new row is
still *added*, with the old row named as closest. 60 for related rows is above the 56–59 that unrelated rows
reached on the fixture while that limit was tuned.

**Decisions carry over.** Comparing never changes the older document. For an unchanged
pair, the older row's status, edited text and note are copied to the newer row, unless
that row already has its own decision; the row then says where they came from
("Decision carried over from REQ-008 in tmp117_revB.pdf"). For a changed pair the
acceptance is not carried: the newer row stays as it is, is marked "review again", and shows the
previous decision and note. The summary says how many decisions were carried over;
comparing again carries nothing new.

**Exports.** "CSV" and "Excel" above the comparison (or
`GET /compare/{old}/{new}?format=csv|xlsx`) contain one line per row with the class, both
codes, both quotes, both pages, the changed values, the kinds of change, the related code
and the carried-over status.

### Real pairs: TMP117 Rev B → C → D

Two archived revisions of the TI TMP117 datasheet (`SNOSD82B`, `SNOSD82C`; URLs and
SHA-256 in `eval/fetch_samples.py`) and the current one (`SNOSD82D`):

```bash
python -m eval.fetch_samples          # downloads into samples/ (never committed)
python -m eval.run_compare --old samples/tmp117_revB.pdf --new samples/tmp117_revC.pdf
python -m eval.run_compare --old samples/tmp117_revC.pdf --new samples/tmp117.pdf
```

Each run extracts both PDFs from scratch (Qdrant and Ollama needed) and writes
`eval/results/compare_<old>_<new>.md` and `.json`.

| Pair | Rows (old / new) | Unchanged | Changed | Added | Removed |
|---|---|---|---|---|---|
| Rev B → Rev C | 73 / 72 | 64 | 6 | 2 | 3 |
| Rev C → Rev D | 72 / 67 | 65 | 1 | 1 | 6 |

Checked against each PDF's revision history and page text:

- **Rev B → C, changed value:** "The TMP117 operates on a power-supply range from
  1.8 V to 5.5 V" became "from 1.7 V to 5.5 V" (p. 35), shown as `1.8 V → 1.7 V`. The
  revision history lists the 1.7 V minimum supply.
- **Rev B → C, changed condition and added row:** the single "V+ Supply voltage 1.8
  3.3 5.5 V" row of the recommended operating conditions gained "TA = -55 °C to 150 °C"
  (`– → -55 °C`, `– → 150 °C`), and a new row "TA = -55 °C to 70 °C 1.7 5.5 V" is
  *added* with "closest: REQ-007" (p. 5).
- **Rev B → C, removed and added:** the RC filter rule "RF in Figure 39 must be less than
  0.5 kΩ and CF must be at least 100 nF" is no longer in Rev C (p. 35), and the new I2C
  note "… must not be connected to an I2C bus during active communication" is added
  (p. 20). A typo fix, "Mount the TMP116" → "Mount the TMP117", is a *wording* change.
- **Rev C → D:** the one changed row, "SN2001088 must not be connected …" → "TMP117 must
  not be connected …" (p. 20), is exactly the only entry of the Rev D revision history
  ("Changed device numbers in the Bus Overview section").

Not every difference is a document change. Each revision is extracted separately, and
the extraction quotes some passages differently from run to run: in Rev C → D the six
removed rows and the one added row are on both PDFs word for word, and in Rev B → C
three rows of one paragraph on p. 36 were extracted as one row in Rev C (shown as a
changed row plus two removed rows that name it as closest), and two quotes were one
sentence longer (shown as changed). Long-term stability (300 → 1000 hours) changed too, but it
is in a characteristics table that is not extracted, so it cannot be compared.

## Exporting to ReqIF

ReqIF (OMG Requirements Interchange Format, version 1.2) is the format requirements tools
such as IBM DOORS, DOORS Next and Siemens Polarion use to exchange requirements. "ReqIF"
next to CSV and Excel in the Requirements tab, or
`GET /documents/{id}/requirements?format=reqif`, downloads the table as a `.reqif` file
(`application/xml`, named `<document>_requirements.reqif`, or `..._all.reqif` with
`scope=all`). `format=reqifz` gives the same file in a zip (`.reqifz`). The scope is the
same as for the other exports: accepted rows (default) or all rows with their status.

**Names.** Attribute names follow the prostep ivip *ReqIF Implementation Guide* v1.10
(January 2024) where it defines a standard attribute: `ReqIF.ForeignID`, `ReqIF.Text`,
`ReqIF.ChapterName`, `ReqIF.Name` and `ReqIF.Description`. The guide reserves the
`ReqIF.` prefix for those, so every other attribute is prefixed `reqTrace.`.

| Attribute (LONG-NAME) | Datatype | Value |
|---|---|---|
| `ReqIF.ForeignID` | String | The code, `REQ-###` |
| `ReqIF.Text` | XHTML | The requirement: the edited text if there is one, otherwise the extracted text (paraphrase, else quote). Line breaks become `<br/>` |
| `reqTrace.TextPlain` | String | `ReqIF.Text` as plain text, for tools that do not read XHTML |
| `reqTrace.OriginalText` | String | The extracted text before any edit |
| `reqTrace.Quote` | String | The verbatim quote from the PDF |
| `reqTrace.Kind` | Enumeration | `obligation`, `limit` |
| `reqTrace.Type` | Enumeration | `functional`, `performance`, `electrical`, `interface`, `environmental`, `safety`, `layout`, `process`, `other` |
| `reqTrace.SourceDocument` | String | The PDF's file name |
| `reqTrace.Page` | Integer | The page of the quote |
| `reqTrace.ReviewStatus` | Enumeration | `proposed`, `accepted`, `rejected` |
| `reqTrace.ReviewerNote` | String | The reviewer's note |
| `reqTrace.ReviewedAt` | Date | Time of the review decision (UTC) |
| `reqTrace.QualityFlags` | Enumeration, multi-valued | `vague`, `missing_unit`, `compound` |

An empty value (no note, no review yet, no flags) is left out, which ReqIF reads as
"not set". Strings are limited to 65,535 characters, as the guide asks for a limit.
The specification carries `ReqIF.Name` (the file name) and `ReqIF.Description` (where
the rows come from).

**Structure.** One `SPECIFICATION` per exported document. A requirement's section is
found again from the document's chunks (the chunk on its page that holds the quote best
gives the heading path, as in the revision comparison). Each heading becomes a chapter
object, a `SPEC-OBJECT` of type "Chapter" whose only attribute is `ReqIF.ChapterName`,
and the nesting of `SPEC-HIERARCHY` elements gives the levels, as the guide recommends
instead of XHTML headings. Requirements sit under their deepest heading in page order;
a row without a known section stays at the top level. On TMP117 this gives, for example,
`7 Detailed Description > 7.5 Programming > 7.5.3 I 2 C and SMBus Interface > 7.5.3.1
Serial Interface > 7.5.3.1.1 Bus Overview > REQ-017` (heading text as the PDF parser
read it).

**Identifiers.** Every `IDENTIFIER` is `_` followed by a UUID v5 of the PDF's SHA-256
and the requirement code (for a chapter, its heading path; for datatypes and attribute
definitions, their fixed names). An XML ID cannot start with a digit, hence the `_`.
Exporting the same document again gives the same identifiers, so a tool that imported
the file before updates its objects instead of creating duplicates. The guide requires
identifiers to stay the same across exports. A new revision of a datasheet is a
different PDF and gets new identifiers. `LAST-CHANGE` is the review time, or the
extraction time for rows nobody has reviewed. The header has the creation time,
`REQ-IF-TOOL-ID` `reqTrace`, `SOURCE-TOOL-ID` `reqTrace 0.1.0` and the file name as
title. It is the only part that differs between two exports of the same table.

**Checked in tests.**
- Every test export is validated against the official ReqIF 1.2 schema, fully offline
  (see [tests/schemas/README.md](tests/schemas/README.md) for the files and their
  licences).
- It is parsed back, and every attribute of every row is compared with the original:
  Unicode (µ, μ, Ω, °, en dashes, typographic quotes), `<` and `&`, empty notes, edited
  and unedited text, every status, and flags.
- strictdoc's [`reqif`](https://github.com/strictdoc-project/reqif) library (Apache-2.0,
  dev dependency only) reads the same file as an independent parser and must find the
  same values.

**Opening a file.** Import it into a ReqIF tool such as IBM DOORS, DOORS Next or
Polarion, or open it in a ReqIF editor such as Eclipse ProR (part of the archived Eclipse
RMF project) or formalmind Studio. Import into these tools has not been tested yet (see
Limitations). For a quick
look without a requirements tool, `reqif dump file.reqif out.html` (installed with the
dev dependencies) writes an HTML page of the contents, and
`reqif validate --use-reqif-schema file.reqif` checks it.

## Architecture

```mermaid
flowchart LR
    UI["React UI<br/>(nginx)"] -->|/api| API["FastAPI"]
    API --> DB[("SQLite<br/>drawers, documents,<br/>requirements")]
    API --> FS[("PDF files<br/>volume")]
    API -->|dense + BM25 vectors| Q[("Qdrant<br/>hybrid search")]
    API -->|parse| DL["Docling<br/>(CPU)"]
    API -->|embed| FE["FastEmbed<br/>multilingual-e5-large + BM25<br/>(CPU)"]
    API -->|JSON schema| OL["Ollama on host<br/>qwen3:4b (GPU)"]
```

See [docs/architecture.md](docs/architecture.md) for the ingestion, question and
extraction flows.

## Quick start

Requirements: Docker with Compose, and [Ollama](https://ollama.com) on the host.

```bash
ollama pull qwen3:4b          # about 2.5 GB, fits in 6 GB of VRAM
git clone <this repository> reqtrace && cd reqtrace
docker compose up --build
```

Open <http://localhost:8080> for the UI and <http://localhost:8000/docs> for the API.
If port 8080 is already in use, start with another one, for example
`FRONTEND_PORT=8090 docker compose up --build`.

The first upload downloads the Docling layout models and the embedding models (about
2.5 GB in total) into the `reqtrace_data` volume, so it takes several minutes and needs
internet access. Later uploads of a short datasheet take about 30 seconds on a CPU, and
the 50-page TMP117 datasheet about 2.5 minutes (see [Performance](#performance)). A PDF
that was uploaded before, for example into a second drawer, is not parsed again.

GPU parsing and embedding inside Docker is optional; see [Performance](#performance).

### Without Docker (development)

```bash
docker run -d -p 6333:6333 qdrant/qdrant:v1.20.0
uv venv --python 3.12 && uv pip install -e ".[dev]"   # or: python -m venv .venv && pip install -e ".[dev]"
uvicorn app.main:app --reload --port 8000
cd frontend && npm ci && npm run dev                  # http://localhost:5173
```

### Choosing the model

`qwen3:4b` is the default because it fits fully on a 6 GB GPU with an 8192-token
context. For better answers, `qwen3:8b` (5.2 GB) is an option: set `LLM_MODEL=qwen3:8b`.
On a 6 GB card part of it runs on the CPU, so it is noticeably slower. The newer
`qwen3.5:4b` is also worth trying. The evaluation below was run only with `qwen3:4b`.

## Configuration

All settings are environment variables (or a `.env` file; see `.env.example`).

| Variable | Default | Purpose |
|---|---|---|
| `DATA_DIR` | `./data` | SQLite database and uploaded PDFs |
| `DATABASE_URL` | SQLite in `DATA_DIR` | SQLAlchemy URL |
| `MODELS_CACHE_DIR` | FastEmbed default | Where embedding models are cached |
| `QDRANT_URL` | `http://localhost:6333` | Qdrant server |
| `QDRANT_COLLECTION` | `reqtrace_chunks` | Collection name |
| `DENSE_MODEL` | `intfloat/multilingual-e5-large` | FastEmbed dense model |
| `DENSE_QUERY_PREFIX` / `DENSE_PASSAGE_PREFIX` | `query: ` / `passage: ` | E5 prefixes; empty for other models |
| `SPARSE_MODEL` | `Qdrant/bm25` | Sparse model |
| `EMBEDDING_THREADS` | all logical cores | CPU threads for the dense model |
| `EMBEDDING_BATCH_SIZE` | `1` | Chunks per embedding call at ingestion: `1` is fastest on a CPU, `16` on a GPU |
| `EMBEDDING_DEVICE` | `cpu` | `cuda` embeds on an NVIDIA GPU (needs `onnxruntime-gpu`, as in the GPU image); falls back to the CPU |
| `PARSE_THREADS` | `0` | Docling threads; `0` = one per logical core |
| `PARSE_TABLE_MODE` | `fast` | Docling table structure model: `fast` or `accurate` (slower, more exact on complex tables) |
| `PARSE_DEVICE` | `cpu` | `cuda` or `auto` runs Docling's layout and table models on an NVIDIA GPU; falls back to the CPU |
| `PARSE_CACHE` | `true` | Reuse the parsed result of a PDF with the same content; stored in `DATA_DIR/cache/parsed`, safe to delete |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Ollama (Docker: `http://host.docker.internal:11434`) |
| `LLM_MODEL` | `qwen3:4b` | Ollama model tag |
| `LLM_NUM_CTX` | `8192` | Context window |
| `LLM_TIMEOUT_SECONDS` | `300` | Per-request timeout |
| `LLM_THINK` | `false` | Thinking mode for free-text calls (structured calls always off) |
| `RETRIEVAL_TOP_K` | `8` | Chunks given to the LLM (maximum 10) |
| `RETRIEVAL_MAX_PER_PAGE` | `2` | At most this many of those chunks from one page |
| `RETRIEVAL_PREFETCH_LIMIT` | `20` | Candidates per search before fusion |
| `CHUNK_MAX_CHARS` / `CHUNK_OVERLAP_CHARS` | `1500` / `200` | Chunk size and overlap |
| `INGEST_MIN_WORDS` | `1` | A text or table block with fewer words (two or more letters; capitals-only tokens in short text do not count) is not indexed unless it holds a value with a unit or an instruction; `0` turns this off |
| `INGEST_REPEATED_MIN_PAGES` | `3` | Short text found on at least this many pages is a page header or footer and is not indexed; `0` turns this off |
| `INGEST_REPEATED_MAX_CHARS` | `60` | Longest text that can count as a header or footer |
| `MAX_UPLOAD_MB` | `50` | Upload size limit |
| `TEMPORARY_TTL_HOURS` | `24` | Lifetime of documents in temporary drawers |
| `CLEANUP_INTERVAL_MINUTES` | `15` | How often expired documents are removed |
| `QUOTE_MATCH_THRESHOLD` | `90` | Fuzzy match score (0–100) a quote needs |
| `QUOTE_MIN_CHARS` | `15` | Shorter quotes are rejected |
| `REQUIREMENT_SUPPORT_THRESHOLD` | `0.75` | Share (0–1) of a paraphrase's significant terms its quote must contain |
| `EXTRACTION_SKIP_SECTIONS` | revision history, contents, legal notices, packaging, … | JSON list of regular expressions; a section whose heading (without its number) matches one in full is not read |
| `EXTRACTION_SCREEN_SECTIONS` | detailed description, overview, characteristics, register maps, … | The same for descriptive sections: only sentences with obligation wording go to the model, tables are not read |
| `EXTRACTION_SCREEN_TOP_SECTIONS` | description, features, applications | The same, but only for the first heading of a section path (the front page of a datasheet) |
| `EXTRACTION_PARAPHRASE` | `false` | Ask the model for a paraphrase of each quote (slower; see Evaluation) |
| `EXTRACTION_GROUP_CHARS` | `3000` | Size of one model call: consecutive chunks of a top-level section are grouped up to this many characters |
| `EXTRACTION_CONCURRENCY` | `1` | Parallel model calls; only useful when Ollama has parallel slots that fit in VRAM |
| `DEDUP_THRESHOLD` | `92` | Similarity above which requirements are merged |
| `COMPARE_MIN_SCORE` | `75` | Revision comparison: least similarity (0–100) for two rows to be the same requirement |
| `COMPARE_RELATED_SCORE` | `60` | Revision comparison: least similarity for an added or removed row to name its closest counterpart (possible split or merge) |
| `CORS_ORIGINS` | `["http://localhost:5173"]` | Allowed browser origins |

## Performance

Ingestion of the 50-page TMP117 datasheet (median of three runs, models already loaded,
parse cache off). Machine: Windows 11, AMD Ryzen 5 5500 (6 cores, 12 threads), 16 GB RAM,
NVIDIA RTX 3050 6 GB; Docker Desktop with WSL2 (12 CPUs, 8 GB). Before: the code of
`main` on 2026-11-24; after: the current defaults.

| | Parsing | Dense embedding | Sparse, chunking, upsert | Total | Change |
|---|---|---|---|---|---|
| Docker, before | 191.5 s | 154.3 s | 0.3 s | 345.0 s | |
| Docker, after | 85.9 s | 50.8 s | 0.4 s | 136.9 s | −60% |
| Windows host, before | 210.6 s | 186.6 s | 0.4 s | 397.6 s | |
| Windows host, after | 84.6 s | 62.2 s | 0.5 s | 145.5 s | −63% |
| Windows host, after, `PARSE_DEVICE=cuda` | 23.1 s | 68.3 s | 0.4 s | 91.1 s | −77% |
| Windows host, after, parsing and embedding on the GPU | 45.0 s | 7.4 s | 0.3 s | 52.6 s | −87% |
| Same PDF again (parse cache hit), host | 0.0 s | 62.0 s | 0.3 s | 62.3 s | |

With the optional GPU image (`docker-compose.gpu.yml`, parsing on the GPU, embedding on
the CPU), Docker took 86.3 s (parsing 23.0 s, dense embedding 61.2 s), −75%.

What made the difference, on the CPU:

- **Table structure is most of the parsing time.** Docling's TableFormer took 215 of the
  222 s on the host. Its `fast` mode cut parsing to about 80 s. On TMP117 every row of the
  ratings tables is read identically in both modes, and the benchmark's retrieval, answer
  and extraction numbers did not drop (see below). `PARSE_TABLE_MODE=accurate` switches
  back.
- **Embedding without padding.** The model pads every text of a batch to the longest one,
  so batches that mix a heading with a full table waste most of the work. One chunk per
  call (and length-sorted batches when `EMBEDDING_BATCH_SIZE` is raised) gives identical
  vectors in a third of the time.
- **All cores.** Docling used 4 threads and ONNX Runtime fewer threads than cores by
  default; both now use every logical core.
- **Same PDF, no second parse.** The parsed result is cached by content hash, so uploading
  a datasheet into another drawer only embeds it.

Tried and not kept: larger page and model batch sizes in Docling (no gain), and
overlapping parsing with embedding (both already use all cores; together they took
205.8 s against 205.9 s one after the other).

Quality on the TMP117 benchmark, before and after: retrieval hit rate @8 92 / 100 / 100%
(dense / bm25 / hybrid) both times; answer accuracy 73 / 73 / 85% before and
81 / 73 / 85% after; refusal accuracy unchanged; extraction 67 rows, precision 100%,
recall 97%, all 8 ratings-table limits, both times.

**GPU on a 6 GB card shared with Ollama.** `qwen3:4b` takes 3.9 GB and the Windows desktop
about 1 GB, so little is left. With `PARSE_DEVICE=cuda` the parser keeps about 1 GB of
VRAM while the API runs. Ollama still loaded the model fully on the GPU; it generated at
full speed with the Docker GPU image (49 tokens/s) but about 20% slower in one test on
the host (39 instead of 49 tokens/s). With the embedding model on the
GPU as well, the two together need more memory than is free, and the Windows driver can
silently move GPU memory into system RAM. The defaults therefore keep both on the CPU,
and `ollama ps` stays at `100% GPU`. On a card with at least 2–3 GB free next to the LLM,
`PARSE_DEVICE=cuda` (and `EMBEDDING_DEVICE=cuda` with `EMBEDDING_BATCH_SIZE=16`) is
worth it.

**GPU in Docker** needs Docker Desktop with WSL2 (Windows) or the NVIDIA Container Toolkit
(Linux). It is optional; the default compose file needs no GPU:

```bash
docker compose -f docker-compose.yml -f docker-compose.gpu.yml up --build
# PARSE_DEVICE=cuda by default there; add EMBEDDING_DEVICE=cuda EMBEDDING_BATCH_SIZE=16
# only when the GPU has room for both next to the LLM.
```

The GPU image installs the CUDA builds of PyTorch and ONNX Runtime and is several GB
larger. To measure your own machine: `python -m eval.bench_ingestion --pdf <file> --runs 3`.

## API overview

| Method and path | Purpose |
|---|---|
| `GET /health` | Status of the API, Qdrant and Ollama (and whether the model is pulled) |
| `POST /drawers` | Create a drawer (`name`, `is_temporary`) |
| `GET /drawers` | List drawers with document counts |
| `PATCH /drawers/{id}` | Rename a drawer |
| `DELETE /drawers/{id}` | Delete a drawer with its documents, vectors and files |
| `POST /drawers/{id}/documents` | Upload a PDF; returns `202` and ingests in the background |
| `GET /drawers/{id}/documents` | List documents and their status (`processing`, `ready`, `failed`); while processing, `ingest_pages_done` of `page_count` pages are parsed |
| `GET /documents/{id}/file` | The PDF |
| `DELETE /documents/{id}` | Delete a document with its vectors and file |
| `POST /ask` | `question`, optional `drawer_id`, optional `doc_ids` → `answer`, `answered`, `sources` (each with `filename`, `doc_id`, `page`, `snippet`, and `highlights`: every evidence passage the answer relies on from that page, exactly as in the page text, for the page view to mark; `highlight` is the first of them) and `lines` (one per claim, with the indexes of its sources). With `"debug": true` (off by default) also `debug`: the searched phrasings, the retrieved chunks with rank, page and score, and each discarded claim with its reason |
| `POST /documents/{id}/requirements` | Start extraction (`202`); poll the GET endpoint for progress |
| `GET /documents/{id}/requirements` | The table (`id`, `code`, `kind`, `quote`, `page`, `type`, `paraphrase`, `verified`, `status`, `edited_text`, `reviewer_note`, `reviewed_at`, `not_found`, `requirement_text`), rejection counts, `skipped_sections`, `elapsed_seconds`, `flags` (code, source, explanation and the words that set it), `counts` per review status (and `flagged`) and the merge of the latest extraction (`kept`, `added`, `no_longer_found`). `?status=proposed\|accepted\|rejected\|not_found\|flagged` filters the rows. `?format=csv`, `?format=xlsx` or `?format=reqif` (ReqIF 1.2, `application/xml`; `reqifz` for the zipped file) downloads the accepted rows; add `&scope=all` for every row with its review status, note and time |
| `PATCH /requirements/{id}` | Review one row: `status`, `edited_text` (`null` restores the original), `reviewer_note`. Fields left out are unchanged; a status records `reviewed_at`, `proposed` clears it. The quote and the page cannot be changed |
| `POST /documents/{id}/requirements/review` | `ids` and `status`: the same status for several rows in one transaction. If any id belongs to another document, nothing changes (`422`) |
| `POST /compare` | `old_document_id`, `new_document_id`: compare the extracted requirements of two documents (any drawers) and carry review decisions over to unchanged rows. Each row has its `class`, both sides (code, quote, page, status, note), `score`, `changes`, value pairs, a word diff and `related_code`; plus `counts` and `carried_over`. `409` while either extraction is missing or running, `422` for the same document twice |
| `GET /compare/{old_id}/{new_id}` | The same comparison without carrying anything over; `?format=csv` or `?format=xlsx` downloads it |

## Evaluation

Two benchmarks measure the same code, model and machine:

- **synthetic**: an 8-page datasheet for a *fictional* pressure transmitter, generated by
  [eval/make_sample_pdf.py](eval/make_sample_pdf.py) and shipped with the repository,
  with 37 questions ([eval/questions.jsonl](eval/questions.jsonl)).
- **real (TMP117)**: the public TI TMP117 temperature-sensor datasheet (Rev. D, 50
  pages). The PDF is TI's and is not in the repository; a script downloads it and checks
  its SHA-256. 32 questions and 109 hand-labelled obligations and limits, all taken from
  the PDF text ([eval/tmp117/](eval/tmp117/README.md)).

How to reproduce (Ollama and Qdrant running, see Quick start):

```bash
python -m eval.fetch_samples              # downloads samples/tmp117.pdf and verifies it
python -m eval.run_eval --dataset tmp117  # or without --dataset for the synthetic one
```

Each run indexes the document into a separate collection, asks every question in the
three search modes and writes `eval/results/<dataset>.md` and `.json`. It reports:

- **Hit rate @5 / @8**: an expected page is among the first 5, or among all 8, chunks
  the model sees.
- **Answer accuracy**: the answer is given and states every expected value. Values are
  compared by number and unit in any notation ("approximately 120 grams" matches
  "120 g"); a different value or unit never matches.
- **Refusal accuracy**: questions the document cannot answer get "not found".
- With labels, **extraction precision and recall** per kind, with the missed and extra
  items.

### Results

Real runs on 2026-11-20 · LLM `qwen3:4b` (Ollama, NVIDIA RTX 3050 6 GB) · dense
embeddings `intfloat/multilingual-e5-large` on the CPU · Windows 11.

| Benchmark | Mode | Hit rate @5 | Hit rate @8 | Answer accuracy | Refusal accuracy | Avg answer time |
|---|---|---|---|---|---|---|
| synthetic | dense | 97% | 100% | 100% | 100% | 4.5 s |
| synthetic | bm25 | 97% | 97% | 97% | 100% | 4.0 s |
| synthetic | hybrid | 97% | 100% | 100% | 100% | 3.8 s |
| real (TMP117) | dense | 92% | 92% | 73% | 100% | 6.6 s |
| real (TMP117) | bm25 | 100% | 100% | 73% | 100% | 7.0 s |
| real (TMP117) | hybrid | 96% | 100% | 85% | 83% | 6.1 s |

Synthetic: 30 answerable and 7 unanswerable questions (5 in Bosnian), ingestion 28 s.
TMP117: 26 answerable and 6 unanswerable questions (8 in Bosnian), ingestion 412 s.
These are the runs after the extraction changes of issue #2; the accuracies are the
same as in the first run that day, only the times differ by a few tenths of a second.

By language, hybrid mode:

| Benchmark | Language | Answer accuracy | Refusal accuracy |
|---|---|---|---|
| synthetic | English | 100% (26) | 100% (6) |
| synthetic | Bosnian | 100% (4) | 100% (1) |
| real (TMP117) | English | 80% (20) | 100% (4) |
| real (TMP117) | Bosnian | 100% (6) | 50% (2) |

**What the real benchmark shows.** Retrieval holds up on the 50-page datasheet (an
expected page is among the 8 chunks for 92–100% of the questions), but answers are
worse than on the synthetic document: 73–85% instead of 97–100%. The failures in hybrid
mode, by cause (seen again with the debug details):

- *Correct answer dropped by verification* (2 questions): the model answered "as close
  as possible to the supply and ground pins" and "1001000x", but the claims cited no
  excerpt, and only claims with numbers are matched to the evidence afterwards.
- *Model did not answer although the passage was retrieved* (1): the conversion time
  of 15.5 ms.
- *Wrong value from a table* (1): the typical shutdown current was answered with the
  maximum column (0.5 µA instead of 0.15 µA). Page 14 of the datasheet also contradicts
  the table (250 nA).
- *Unanswerable question answered* (1): "Koju brzinu CAN sabirnice podržava TMP117?"
  was answered with the I2C clock range. The numbers are in the cited passage, so the
  number check passes; nothing checks that the passage is about CAN.

The ten questions used during development (t01–t10) are all answered correctly in
hybrid mode. The benchmark is a single run and results vary: asked again on an index
built with the same code, two of the failed questions (in hybrid and BM25 mode) were
answered correctly.

**Synthetic results and the new matching.** The synthetic set was scored with plain
keyword matching before. Re-scoring the stored answers with value-aware matching changed
exactly one question: "approximately 120 grams" for "120 g" (q19) now counts as correct
in dense and hybrid mode, so those modes moved from 97% to 100%. BM25 still refuses
that question.

**Read the synthetic numbers with care.** The synthetic document is clean, born-digital
and small, so retrieval is easy and the three modes can hardly be told apart on it. The
TMP117 benchmark is one real document; other datasheets will differ. To measure your
own document:

```bash
python -m eval.run_eval --pdf samples/your_datasheet.pdf --questions your_questions.jsonl
```

### Requirement extraction

`python -m eval.run_extraction_eval` runs extraction on synthetic fixtures with labelled
ground truth ([eval/extraction_fixtures.py](eval/extraction_fixtures.py)):

- **reading**: a reading with nothing to extract (description plus a table of default
  values);
- **lab assignment**: a lab with fifteen imperative or "must" tasks (three of them after
  an introductory phrase or about testing), mixed with learning objectives, a
  description after an introductory phrase ("When a filter matches nothing, the empty
  state says so."), code, a test table, a troubleshooting table and closing remarks;
- **datasheet**: a datasheet-style document with a feature list, overview, revision
  history, absolute maximum ratings (one row has a cell that wraps over two lines),
  recommended operating conditions, a register map, behaviour descriptions, layout
  guidelines, a troubleshooting table and a legal notice. It also has an obligation in
  the "Description" overview and one in the detailed description's overview, an
  instruction after a purpose phrase without a comma, an instruction whose verb is not
  on the verb list, a passive recommendation, and two descriptions that must stay out.

Results of real runs with `qwen3:4b`, paraphrase off (2026-11-20). "Before" is the code
before issue #2 run on the same, extended fixtures:

| Fixture | Version | Rows | Precision obligation | Recall obligation | Precision limit | Recall limit | s/call |
|---|---|---|---|---|---|---|---|
| reading | before | 0 | n/a | n/a | n/a | n/a | 1.8 |
| reading | after | 0 | n/a | n/a | n/a | n/a | 1.9 |
| lab assignment | before | 15 | 1.00 | 1.00 | n/a | n/a | 2.8 |
| lab assignment | after | 15 | 1.00 | 1.00 | n/a | n/a | 2.9 |
| datasheet | before | 12 | 1.00 | 0.64 | 1.00 | 0.83 | 5.3 |
| datasheet | after | 16 | 1.00 | 0.91 | 1.00 | 1.00 | 3.9 |

Before, the datasheet missed the wrapped ratings row (Docling reads the two-line cell
"Voltage at SCL, SDA and ALERT" in the wrong word order), both obligations in
descriptive sections, the instruction without a comma and the verb outside the list.
After, the only miss is "Wait at least 2 ms after power-up before the first read." in
the detailed description: the screen sends it to the model, which does not name it as
an obligation (in two runs out of two). The fixtures were written alongside the rules
they test; they show that the targeted failure modes are handled, not how well the
rules generalise.

**TMP117 against hand labels** (`python -m eval.run_eval --dataset tmp117`). "Before"
is the run of issue #1, "after" the run with the changes of issue #2, both on
2026-11-20 on the same machine:

| Kind | Version | Rows | Precision | Required labels | Found | Recall |
|---|---|---|---|---|---|---|
| obligation | before | 39 | 100% | 67 | 51 | 76% |
| obligation | after | 58 | 100% | 67 | 65 | 97% |
| limit | before | 9 | 100% | 8 | 8 | 100% |
| limit | after | 9 | 100% | 8 | 8 | 100% |
| all | before | 48 | 100% | 75 | 59 | 79% |
| all | after | 67 | 100% | 75 | 73 | 97% |

Extraction took 85 s after against 75 s before (+13%). Measured the same day with the
same harness (`python -m eval.run_extraction_eval --pdf samples/tmp117.pdf`), the
version before took 81 s and the version after 95 s (+17%). Of the 34 optional labels
(timing rows, ESD ratings, generic I2C rules, legal text; see
[eval/tmp117/README.md](eval/tmp117/README.md)), 7 were extracted after and 2 before.
Every saved row states a labelled item.

The two obligations still missed are screened sentences that the model did not name:
"Only reprogram the general-purpose EEPROM[4:1] locations if NIST traceability is not
desired" (page 18) and the EEPROM1 register's "To support NIST traceability do not
delete or reprogram the EEPROM[1] register" (page 30). Both are found on the page and
classified as obligations when given directly; the same rule for EEPROM3 (page 32, with
a comma) is found.

`python -m eval.run_extraction_eval --pdf <file>` measures an unlabelled document. On
the public TI TMP117 datasheet (50 pages, not shipped with the repository) the tables
below compare the first version with the one before issue #2. With issue #2 the same
harness reports 51 chunks in 11 calls (2 of them screened sentences), 57 sections and
tables skipped, 49 sections screened, 3,710 output tokens and 95 s.

Pipeline:

| | First version | Before issue #2 |
|---|---|---|
| Chunks sent to the model | 187 (187 calls) | 27 (9 calls), plus 2 ratings tables read directly |
| Sections and tables skipped | 0 | 78 |
| Output tokens | 51,964 | 3,447 |
| Extraction time (RTX 3050, model 100% on the GPU) | 1,193 s | 89 s |

Results:

| | First version | Before issue #2 |
|---|---|---|
| Rows saved | 334 (137 typed "other") | 50 (40 obligations, 10 limits) |
| Rejected: quote not on page | 160 | 1 |
| Rejected: requirement not supported / not an obligation or limit | 96 | 33 |

The ten limits were the eight rows of the absolute maximum ratings and recommended
operating conditions tables, a bus timing row and the stated supply range. Timing
rows are now never limits: a Docker run after that change saved 48 rows (39
obligations, 9 limits) in 100 s, and the timing row is gone. The
obligations come from the pin table, the application, power-supply and layout sections.

**Paraphrase on or off.** The paraphrase changes no row on the fixtures, but it doubles
the generated text. Per model call it took 3.7 s instead of 2.3 s on the lab and 10.1 s
instead of 6.7 s on the datasheet. On TMP117 the run took 142 s instead of 89 s. It is
therefore off by default (`EXTRACTION_PARAPHRASE`).

**Parallel requests.** With `OLLAMA_NUM_PARALLEL=2` the model no longer fits in 6 GB:
5.4 GB, 21% on the CPU. Two parallel calls took 101 s against 89 s for one call on a
normal server, so extraction stays sequential (`EXTRACTION_CONCURRENCY=1`).

## Design decisions

- **Why hybrid search.** Datasheets mix prose with part numbers, register addresses and
  exact values. BM25 matches tokens like `40010` or `IP69K` that dense embeddings blur.
  Dense search matches paraphrases and other languages (a Bosnian question finds an
  English datasheet). Qdrant fuses both with Reciprocal Rank Fusion, so there is no
  hand-tuned weighting.
- **Why the quote is the requirement.** A requirement table is only useful if every row
  can be trusted. The model proposes quotes; reqTrace finds each one in the original
  PDF's text layer and stores the matched page text itself. Whether that text is an
  obligation, a limit or a description is decided by fixed rules on the quote, not by
  the model's opinion. A paraphrase, when enabled, is shown only if it uses the quote's
  terms, numbers and strength, and never adds "must" to a plain statement.
- **Why skip and screen sections first.** On a 50-page datasheet most text is
  features, behaviour descriptions, register maps and legal pages. Deciding by heading
  before any model call removed more than 80% of the chunks, most of the false rows and
  most of the time. Descriptive sections are screened rather than skipped, because they
  do hold some obligations; the screen sends only the sentences with obligation wording,
  so the cost stays small. A rule matches a whole heading, never a word inside it:
  "Description" is the front-page overview, "Detailed Description" is not the same
  section.
- **Why CPU embeddings.** On a 6 GB GPU every megabyte goes to the LLM and its context.
  Embedding a datasheet on the CPU takes seconds, while a model that does not fit in VRAM
  is many times slower.
- **Structured output everywhere.** Both answers and extraction use JSON schemas with
  temperature 0 and thinking off. For answers the field order matters: evidence first,
  then the decision, then the answer. With the decision first, the 4B model abstained on
  most answerable questions (answer accuracy 24% → 96% after the change).

## Limitations

- **No OCR.** Scanned PDFs are rejected with a clear message.
- **The rules are lexical.** Obligations are recognised by wording, by a list of
  instruction verbs and by the form of a verb at the start of a clause; limits by
  numbers in ratings sections or next to boundary words. A recommendation phrased
  unusually is missed, and a descriptive sentence that happens to contain "recommended"
  or "required" can be kept (for example "The recommended PCB layout minimizes
  self-heating"). Without a comma, where a purpose phrase ends is a guess: in "For low
  power the device enters shutdown" the word "power" reads as an instruction. Such a
  sentence is kept only if the model also proposes it. The verbatim quote is always
  shown.
- **Scope depends on headings.** Sections are skipped, screened or read by their heading
  path. If the PDF parser misses a heading, its text is judged as part of the previous
  section. Documents ingested with an older version of reqTrace keep their old section
  paths; upload them again to get the improved section detection.
- **Only the model's candidates are judged**, apart from passive recommendations, which
  are also taken by rule. If the model does not propose another obligation, the rules
  never see it.
- **Screened sections rely on wording.** In a descriptive section only sentences with
  obligation wording or an instruction reach the model; an obligation phrased as a
  plain statement there is missed. Register-map and other tables of descriptive
  sections are never read, so a "do not write" note that exists only inside a
  bit-field table is not extracted.
- **Claims without numbers need an explicit citation.** A correct text answer ("as
  close as possible to the supply pins") is dropped when the model does not cite an
  excerpt for it; the fallback that finds the excerpt works only for numbers.
- **Grounding checks numbers, not meaning.** A number printed in a cited passage about
  something else can support a wrong answer: on TMP117 a question about a CAN bus,
  which the device does not have, was answered with its I2C clock range.
- **Timing tables are never treated as limits** (see "What is extracted"). Only
  ratings and operating-conditions sections count as limit sections.
- **Heading detection varies.** On the same Docling version, the Linux container missed
  some section headings that the Windows host found, and merged them into the text
  (18 instead of 22 chunks for the test document). Page citations are unaffected because
  chunks never span pages, but section paths in prompts are less precise. The evaluation
  numbers above come from the Windows host run.
- **Fast table mode trades some table detail for speed.** On TMP117 the ratings tables
  are read identically and the benchmark did not drop, but other tables (register maps,
  packaging) come out differently; set `PARSE_TABLE_MODE=accurate` for documents whose
  complex tables matter more than upload time.
- **Small-model limits.** `qwen3:4b` sometimes misses rows or facts in long tables, and
  results can vary between runs.
- **One real document so far.** The real benchmark covers one datasheet (TMP117); other
  documents and layouts will give other numbers.
- **No authentication.** Anyone who can reach the ports can read and delete documents.
  Run it on a trusted machine or network.
- **Conversation history lives in the browser tab** and is lost on reload.
- **Types and flags are keyword rules.** They are fast and predictable, but a
  sentence can match the wrong set of words ("temperature" in a temperature sensor's
  programming rule, "air flow" in a measurement condition), and wording the lists do not
  know is not flagged. Flags inform; the reviewer decides.
- **Review has no user accounts.** A review records when a decision was made, not who
  made it, and there is no history of earlier decisions; the last change wins.
- **Matching after re-extraction is exact.** A row is matched by page and normalised
  quote. If a new run quotes a slightly longer or shorter span of the same sentence, it
  counts as a new row, and the reviewed old one is kept as "not found".

- **Revision comparison inherits extraction variance.** Both revisions are extracted
  separately, so a passage quoted differently in the two runs shows up as changed, or as
  removed and added, although the document did not change (see the TMP117 pairs above).
  Check an added or removed row against the other PDF before acting on it. Only
  extracted rows are compared: a change in a table that is not extracted is not seen.
- **ReqIF import into DOORS and Polarion is untested.** The files validate against the
  ReqIF 1.2 schema and follow the Implementation Guide's names, and two independent
  parsers read them back, but no import into DOORS, DOORS Next or Polarion has been
  tried. How each tool maps the `reqTrace.` attributes and the chapter objects is up to
  its import settings.
- **ReqIF chapters depend on the parsed headings.** A heading the PDF parser missed or
  misread ("I 2 C") shows up the same way in the chapter hierarchy.
- **Comparison does not follow renumbered references.** "Table 1" and "Table 7-1" count
  as the same text, so a reference that really points elsewhere in the new revision is
  not reported as a change.

## Roadmap

- More real, public datasheets in the benchmark (one is measured so far).
- Choosing documents for a question in the UI (the API already supports `doc_ids`).
- OCR for scanned documents as an optional pipeline.
- Re-ranking retrieved chunks with a cross-encoder on long documents.

## Development

```bash
ruff check . && ruff format --check .
python -m tests.schemas.fetch_reqif         # once: OMG ReqIF schema files (else skipped)
pytest -q                                   # no GPU, Ollama or network needed
cd frontend && npm run check:i18n && npm run format:check && npm test && npm run build
```

CI runs these checks in the jobs `backend` and `frontend`. A third job, `docker`, builds
both images without pushing them. CI runs on pull requests and on pushes to `main`.
[docs/repository-settings.md](docs/repository-settings.md) lists the GitHub settings that
make these checks required before merging.

## License

MIT, see [LICENSE](LICENSE).
