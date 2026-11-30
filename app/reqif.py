"""ReqIF 1.2 export of a requirement table.

ReqIF (OMG Requirements Interchange Format) is how requirements tools such as IBM DOORS
and Siemens Polarion exchange requirements. One file holds one SPECIFICATION for the
exported document: chapter objects for its section headings, and under them one
SPEC-OBJECT per requirement.

- **Names** follow the ProSTEP iViP ReqIF Implementation Guide where it has a standard
  attribute (`ReqIF.ForeignID`, `ReqIF.Text`, `ReqIF.ChapterName`, ...); the rest are
  prefixed `reqTrace.` so they never collide with a tool's own attributes.
- **Identifiers** are UUID v5 values derived from the PDF's SHA-256 and the requirement
  code (or the section path, for a chapter), prefixed with "_" because an XML ID cannot
  start with a digit. Exporting the same document again gives the same identifiers, so
  a tool updates the objects it imported before instead of duplicating them.
- **Scope** is the same as for CSV and Excel: accepted rows (default) or all rows.
"""

import hashlib
import io
import uuid
import zipfile
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal
from xml.etree import ElementTree as ET

from app import documents
from app.categories import TYPES
from app.db import Document, ReviewStatus, session_scope
from app.export import ExportScope, select_rows
from app.schemas import FlagCode, RequirementOut
from app.sections import chunks_by_page, section_path
from app.services import Services

REQIF_NS = "http://www.omg.org/spec/ReqIF/20110401/reqif.xsd"
XHTML_NS = "http://www.w3.org/1999/xhtml"
XSI_NS = "http://www.w3.org/2001/XMLSchema-instance"
MEDIA_TYPE = "application/xml"
REQIFZ_MEDIA_TYPE = "application/zip"
TOOL_ID = "reqTrace"
XML_DECLARATION = b'<?xml version="1.0" encoding="UTF-8"?>\n'

# All identifiers live in this UUID v5 namespace (itself a v5 UUID of the tool's name).
NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "https://github.com/tavdovic2/reqtrace/reqif")

KINDS = ("obligation", "limit")
STATUSES = tuple(status.value for status in ReviewStatus)
FLAGS: tuple[FlagCode, ...] = ("vague", "missing_unit", "compound")

DatatypeKind = Literal["string", "xhtml", "integer", "date", "enumeration"]


@dataclass(frozen=True)
class Datatype:
    key: str
    kind: DatatypeKind
    long_name: str
    values: tuple[str, ...] = ()


@dataclass(frozen=True)
class Attribute:
    key: str
    long_name: str
    datatype: str
    multi_valued: bool = False
    description: str = ""


DATATYPES = [
    Datatype("string", "string", "T_String"),
    Datatype("xhtml", "xhtml", "T_XHTML"),
    Datatype("page", "integer", "T_Page"),
    Datatype("date", "date", "T_Date"),
    Datatype("kind", "enumeration", "T_Kind", KINDS),
    Datatype("type", "enumeration", "T_Type", TYPES),
    Datatype("status", "enumeration", "T_ReviewStatus", STATUSES),
    Datatype("flag", "enumeration", "T_QualityFlag", FLAGS),
]
# The guide asks for a sensible limit even where the source has none (section 2.13).
STRING_MAX_LENGTH = 65_535
PAGE_MAX = 100_000

# Requirement attributes, in the order a tool shows them.
REQUIREMENT_ATTRIBUTES = [
    Attribute("id", "ReqIF.ForeignID", "string", description="reqTrace code (REQ-###)."),
    Attribute(
        "text",
        "ReqIF.Text",
        "xhtml",
        description="The requirement: the reviewer's edited text if there is one, otherwise "
        "the extracted text.",
    ),
    Attribute(
        "text_plain",
        "reqTrace.TextPlain",
        "string",
        description="ReqIF.Text as plain text, for tools that do not read XHTML.",
    ),
    Attribute(
        "original",
        "reqTrace.OriginalText",
        "string",
        description="The extracted text before any edit (the paraphrase, else the quote).",
    ),
    Attribute("quote", "reqTrace.Quote", "string", description="Verbatim quote from the PDF."),
    Attribute("kind", "reqTrace.Kind", "kind", description="Obligation or limit."),
    Attribute("type", "reqTrace.Type", "type", description="Requirement type."),
    Attribute("source", "reqTrace.SourceDocument", "string", description="PDF file name."),
    Attribute("page", "reqTrace.Page", "page", description="Page of the quote in the PDF."),
    Attribute("status", "reqTrace.ReviewStatus", "status", description="Review decision."),
    Attribute("note", "reqTrace.ReviewerNote", "string", description="Reviewer note."),
    Attribute("reviewed", "reqTrace.ReviewedAt", "date", description="Time of the decision."),
    Attribute(
        "flags", "reqTrace.QualityFlags", "flag", multi_valued=True, description="Quality flags."
    ),
]
CHAPTER_ATTRIBUTES = [
    Attribute("chapter", "ReqIF.ChapterName", "xhtml", description="Section heading.")
]
SPECIFICATION_ATTRIBUTES = [
    Attribute("name", "ReqIF.Name", "xhtml", description="Name of the exported document."),
    Attribute("description", "ReqIF.Description", "xhtml", description="Where the rows come from."),
]


@dataclass
class SourceDocument:
    """What the export needs to know about the exported PDF."""

    filename: str
    sha256: str
    extracted_at: datetime | None = None
    sections: dict[str, list[str]] = field(default_factory=dict)  # code -> heading path


def identifier(*parts: str) -> str:
    """A stable XML ID: "_" + UUID v5 of the parts."""
    return "_" + str(uuid.uuid5(NAMESPACE, "\x1f".join(parts)))


def _time(value: datetime) -> str:
    """xsd:dateTime in UTC; stored times are naive UTC."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _q(tag: str) -> str:
    return f"{{{REQIF_NS}}}{tag}"


def _sub(parent: ET.Element, tag: str, text: str | None = None, **attrs: str) -> ET.Element:
    element = ET.SubElement(parent, _q(tag), {k.replace("_", "-"): v for k, v in attrs.items()})
    if text is not None:
        element.text = text
    return element


def _datatype_id(key: str) -> str:
    return identifier("datatype", key)


def _enum_id(datatype: str, value: str) -> str:
    return identifier("enum", datatype, value)


def _attribute_id(owner: str, key: str) -> str:
    return identifier("attribute", owner, key)


_TAG = {
    "string": "STRING",
    "xhtml": "XHTML",
    "integer": "INTEGER",
    "date": "DATE",
    "enumeration": "ENUMERATION",
}


def _datatypes(content: ET.Element, changed: str) -> None:
    datatypes = _sub(content, "DATATYPES")
    for datatype in DATATYPES:
        common = {
            "IDENTIFIER": _datatype_id(datatype.key),
            "LAST-CHANGE": changed,
            "LONG-NAME": datatype.long_name,
        }
        if datatype.kind == "string":
            common["MAX-LENGTH"] = str(STRING_MAX_LENGTH)
        if datatype.kind == "integer":
            common |= {"MIN": "0", "MAX": str(PAGE_MAX)}
        element = ET.SubElement(datatypes, _q(f"DATATYPE-DEFINITION-{_TAG[datatype.kind]}"), common)
        if datatype.kind == "enumeration":
            specified = _sub(element, "SPECIFIED-VALUES")
            for key, value in enumerate(datatype.values):
                enum = _sub(
                    specified,
                    "ENUM-VALUE",
                    IDENTIFIER=_enum_id(datatype.key, value),
                    LAST_CHANGE=changed,
                    LONG_NAME=value,
                )
                properties = _sub(enum, "PROPERTIES")
                _sub(properties, "EMBEDDED-VALUE", KEY=str(key), OTHER_CONTENT=value)


def _datatype_of(key: str) -> Datatype:
    return next(d for d in DATATYPES if d.key == key)


def _spec_type(
    parent: ET.Element,
    tag: str,
    key: str,
    long_name: str,
    attributes: list[Attribute],
    changed: str,
) -> None:
    spec_type = _sub(
        parent, tag, IDENTIFIER=identifier("type", key), LAST_CHANGE=changed, LONG_NAME=long_name
    )
    if not attributes:
        return
    container = _sub(spec_type, "SPEC-ATTRIBUTES")
    for attribute in attributes:
        kind = _TAG[_datatype_of(attribute.datatype).kind]
        attrs = {
            "IDENTIFIER": _attribute_id(key, attribute.key),
            "LAST-CHANGE": changed,
            "LONG-NAME": attribute.long_name,
        }
        if attribute.description:
            attrs["DESC"] = attribute.description
        if kind == "ENUMERATION":
            attrs["MULTI-VALUED"] = "true" if attribute.multi_valued else "false"
        definition = ET.SubElement(container, _q(f"ATTRIBUTE-DEFINITION-{kind}"), attrs)
        type_ref = _sub(definition, "TYPE")
        _sub(type_ref, f"DATATYPE-DEFINITION-{kind}-REF", _datatype_id(attribute.datatype))


def _value(
    values: ET.Element, owner: str, attribute: Attribute, value: str | int | list[str] | None
) -> None:
    """One ATTRIBUTE-VALUE-*; nothing for an empty value."""
    if value is None or value == "" or value == []:
        return
    kind = _TAG[_datatype_of(attribute.datatype).kind]
    if kind == "XHTML":
        element = _sub(values, "ATTRIBUTE-VALUE-XHTML")
        the_value = _sub(element, "THE-VALUE")
        div = ET.SubElement(the_value, f"{{{XHTML_NS}}}div")
        # Line breaks of an edited text survive as <br/>.
        lines = str(value).splitlines() or [""]
        div.text = lines[0]
        for line in lines[1:]:
            ET.SubElement(div, f"{{{XHTML_NS}}}br").tail = line
    elif kind == "ENUMERATION":
        element = _sub(values, "ATTRIBUTE-VALUE-ENUMERATION")
        refs = _sub(element, "VALUES")
        for item in value if isinstance(value, list) else [str(value)]:
            _sub(refs, "ENUM-VALUE-REF", _enum_id(attribute.datatype, item))
    else:
        element = _sub(values, f"ATTRIBUTE-VALUE-{kind}", THE_VALUE=str(value))
    definition = _sub(element, "DEFINITION")
    _sub(definition, f"ATTRIBUTE-DEFINITION-{kind}-REF", _attribute_id(owner, attribute.key))


def requirement_values(row: RequirementOut, source: SourceDocument) -> dict[str, object]:
    """The exported value of every requirement attribute, by attribute key."""
    original = row.paraphrase or row.quote
    text = row.edited_text or original
    return {
        "id": row.code,
        "text": text,
        "text_plain": text,
        "original": original,
        "quote": row.quote,
        "kind": row.kind,
        "type": row.type if row.type in TYPES else "other",
        "source": source.filename,
        "page": row.page,
        "status": str(row.status),
        "note": row.reviewer_note,
        "reviewed": _time(row.reviewed_at) if row.reviewed_at else None,
        "flags": [flag.code for flag in row.flags],
    }


@dataclass
class _Chapter:
    heading: str
    path: tuple[str, ...]
    children: list["_Chapter | RequirementOut"] = field(default_factory=list)


def _tree(rows: Iterable[RequirementOut], sections: dict[str, list[str]]) -> _Chapter:
    """Rows in page order under nested chapters of their heading path; rows without a
    known section stay at the top level."""
    root = _Chapter("", ())
    index: dict[tuple[str, ...], _Chapter] = {(): root}
    for row in rows:
        node = root
        path: tuple[str, ...] = ()
        for heading in sections.get(row.code, []):
            path = (*path, heading)
            if path not in index:
                index[path] = _Chapter(heading, path)
                node.children.append(index[path])
            node = index[path]
        node.children.append(row)
    return root


def to_reqif(
    requirements: list[RequirementOut],
    source: SourceDocument,
    scope: ExportScope = "accepted",
    now: datetime | None = None,
) -> bytes:
    """The rows in `scope` as a ReqIF 1.2 document (UTF-8 XML)."""
    now = now or datetime.now(UTC)
    rows = select_rows(requirements, scope)
    doc = source.sha256
    extracted = _time(source.extracted_at or now)
    ET.register_namespace("", REQIF_NS)
    ET.register_namespace("xhtml", XHTML_NS)

    root = ET.Element(_q("REQ-IF"), {f"{{{XSI_NS}}}schemaLocation": f"{REQIF_NS} {REQIF_NS}"})
    header = _sub(
        _sub(root, "THE-HEADER"), "REQ-IF-HEADER", IDENTIFIER=identifier("header", doc, scope)
    )
    description = (
        f"Requirements extracted from {source.filename} by reqTrace "
        f"({'accepted rows' if scope == 'accepted' else 'all rows with review status'})."
    )
    _sub(header, "COMMENT", description)
    _sub(header, "CREATION-TIME", _time(now))
    _sub(header, "REQ-IF-TOOL-ID", TOOL_ID)
    _sub(header, "REQ-IF-VERSION", "1.0")
    _sub(header, "SOURCE-TOOL-ID", f"{TOOL_ID} {_version()}")
    _sub(header, "TITLE", source.filename)

    content = _sub(_sub(root, "CORE-CONTENT"), "REQ-IF-CONTENT")
    _datatypes(content, extracted)
    spec_types = _sub(content, "SPEC-TYPES")
    _spec_type(
        spec_types,
        "SPEC-OBJECT-TYPE",
        "requirement",
        "Requirement",
        REQUIREMENT_ATTRIBUTES,
        extracted,
    )
    _spec_type(spec_types, "SPEC-OBJECT-TYPE", "chapter", "Chapter", CHAPTER_ATTRIBUTES, extracted)
    _spec_type(
        spec_types,
        "SPECIFICATION-TYPE",
        "specification",
        "Requirements document",
        SPECIFICATION_ATTRIBUTES,
        extracted,
    )

    objects = _sub(content, "SPEC-OBJECTS")
    tree = _tree(rows, source.sections)

    def changed_of(row: RequirementOut) -> str:
        return _time(row.reviewed_at) if row.reviewed_at else extracted

    def add_object(node: _Chapter | RequirementOut) -> str:
        if isinstance(node, _Chapter):
            object_id = identifier("chapter", doc, *node.path)
            element = _sub(
                objects,
                "SPEC-OBJECT",
                IDENTIFIER=object_id,
                LAST_CHANGE=extracted,
                LONG_NAME=node.heading,
            )
            values = _sub(element, "VALUES")
            _value(values, "chapter", CHAPTER_ATTRIBUTES[0], node.heading)
            type_ref = _sub(element, "TYPE")
            _sub(type_ref, "SPEC-OBJECT-TYPE-REF", identifier("type", "chapter"))
            return object_id
        object_id = identifier("requirement", doc, node.code)
        element = _sub(
            objects,
            "SPEC-OBJECT",
            IDENTIFIER=object_id,
            LAST_CHANGE=changed_of(node),
            LONG_NAME=node.code,
        )
        values = _sub(element, "VALUES")
        data = requirement_values(node, source)
        for attribute in REQUIREMENT_ATTRIBUTES:
            _value(values, "requirement", attribute, data[attribute.key])  # type: ignore[arg-type]
        type_ref = _sub(element, "TYPE")
        _sub(type_ref, "SPEC-OBJECT-TYPE-REF", identifier("type", "requirement"))
        return object_id

    def add_hierarchy(parent: ET.Element, nodes: list[_Chapter | RequirementOut]) -> None:
        if not nodes:
            return
        children = _sub(parent, "CHILDREN")
        for node in nodes:
            object_id = add_object(node)
            is_chapter = isinstance(node, _Chapter)
            hierarchy = _sub(
                children,
                "SPEC-HIERARCHY",
                IDENTIFIER=identifier("hierarchy", object_id),
                LAST_CHANGE=extracted if is_chapter else changed_of(node),  # type: ignore[arg-type]
            )
            _sub(_sub(hierarchy, "OBJECT"), "SPEC-OBJECT-REF", object_id)
            if is_chapter:
                add_hierarchy(hierarchy, node.children)  # type: ignore[union-attr]

    specifications = _sub(content, "SPECIFICATIONS")
    specification = _sub(
        specifications,
        "SPECIFICATION",
        IDENTIFIER=identifier("specification", doc),
        LAST_CHANGE=max([extracted, *(changed_of(r) for r in rows)]),
        LONG_NAME=source.filename,
    )
    spec_values = _sub(specification, "VALUES")
    _value(spec_values, "specification", SPECIFICATION_ATTRIBUTES[0], source.filename)
    _value(spec_values, "specification", SPECIFICATION_ATTRIBUTES[1], description)
    _sub(_sub(specification, "TYPE"), "SPECIFICATION-TYPE-REF", identifier("type", "specification"))
    add_hierarchy(specification, tree.children)

    _indent_outside_xhtml(root)
    # The declaration exactly as the Implementation Guide writes it (section 2.3).
    return XML_DECLARATION + ET.tostring(root, encoding="unicode").encode("utf-8") + b"\n"


def _indent_outside_xhtml(root: ET.Element) -> None:
    """Indent the file for people to read, but leave the XHTML text exactly as written:
    indentation would add spaces to it (an empty line of an edited text, for example)."""
    divs = [(div, div.text, [br.tail for br in div]) for div in root.iter(f"{{{XHTML_NS}}}div")]
    ET.indent(root, space=" ")
    for div, text, tails in divs:
        div.text = text
        for br, tail in zip(div, tails, strict=True):
            br.tail = tail


def source_document(services: Services, doc_id: int, rows: list[RequirementOut]) -> SourceDocument:
    """The exported document: file name, SHA-256 of the PDF (the basis of every
    identifier), extraction time and each row's section path."""
    document = documents.get_document(services, doc_id)
    with session_scope(services.sessions) as session:
        extracted_at = session.get(Document, doc_id).extraction_finished_at  # type: ignore[union-attr]
    digest = hashlib.sha256(documents.file_path(services, doc_id).read_bytes()).hexdigest()
    pages = chunks_by_page(services, doc_id)
    return SourceDocument(
        filename=document.filename,
        sha256=digest,
        extracted_at=extracted_at,
        sections={row.code: section_path(row.quote, row.page, pages) for row in rows},
    )


def to_reqifz(xml: bytes, name: str) -> bytes:
    """A .reqifz archive: a zip holding the .reqif file."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(name, xml)
    return buffer.getvalue()


def _version() -> str:
    from importlib.metadata import PackageNotFoundError, version

    try:
        return version("reqtrace")
    except PackageNotFoundError:
        return "0.1.0"
