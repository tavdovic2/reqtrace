"""The section a requirement comes from.

Requirement rows store their page, not their section. The section is found again from
the document's chunks: of the chunks on the row's page, the one that holds the quote best
gives its heading path ("7 Detailed Description > 7.3 Feature Description"). Used by the
revision comparison and by the ReqIF export's chapter hierarchy.
"""

from rapidfuzz import fuzz

from app.ingestion import SECTION_SEPARATOR
from app.services import Services
from app.verification import normalize

ChunksByPage = dict[int, list[tuple[str, str]]]


def chunks_by_page(services: Services, doc_id: int) -> ChunksByPage:
    """The document's chunks as (section path, normalised text), grouped by page."""
    pages: ChunksByPage = {}
    for chunk in services.store.document_chunks(doc_id):
        pages.setdefault(chunk.page, []).append((chunk.section, normalize(chunk.text)))
    return pages


def section_path(quote: str, page: int, pages: ChunksByPage) -> list[str]:
    """The headings, outermost first, of the chunk on `page` that holds the quote best;
    empty when the page has no chunk or the chunk has no heading."""
    candidates = pages.get(page, [])
    if not candidates:
        return []
    needle = normalize(quote)[:120]
    section, _text = max(candidates, key=lambda c: fuzz.partial_ratio(needle, c[1]))
    return [part.strip() for part in section.split(SECTION_SEPARATOR) if part.strip()]
