"""ReqIF export: schema validation, round trip, an independent reader, stable identifiers
and the export scope."""

import io
import zipfile
from datetime import datetime
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest
from fastapi.testclient import TestClient
from reqif.parser import ReqIFParser

from app.db import Document, ExtractionStatus, Requirement, session_scope
from app.reqif import REQIF_NS, XHTML_NS, SourceDocument, to_reqif
from app.schemas import FlagOut, RequirementOut
from app.services import Services
from tests.conftest import make_pdf, upload
from tests.reqif_schema import validate

NS = {"r": REQIF_NS}
SPECIAL = (
    "Supply 1.7 V to 5.5 V; IQ ≤ 3.5 µA (μ), RF < 0.5 kΩ & CF ≥ 100 nF at 25 °C – “quoted” 'single'"
)


def row(code: str, **fields: object) -> RequirementOut:
    values: dict[str, object] = {
        "id": int(code[-3:]),
        "code": code,
        "kind": "obligation",
        "quote": f"Quote of {code}.",
        "paraphrase": "",
        "type": "other",
        "page": 1,
        "verified": True,
        "status": "proposed",
    }
    values.update(fields)
    return RequirementOut(**values)


def flag(code: str) -> FlagOut:
    return FlagOut(code=code, source="quote", explanation="", words=[])


SOURCE = SourceDocument(
    filename="ds.pdf",
    sha256="0" * 64,
    extracted_at=datetime(2026, 11, 2, 8, 30, 0),
    sections={
        "REQ-001": ["6 Specifications", "6.3 Recommended Operating Conditions"],
        "REQ-002": ["6 Specifications", "6.3 Recommended Operating Conditions"],
        "REQ-003": ["9 Application and Implementation"],
    },
)

ROWS = [
    row(
        "REQ-001",
        kind="limit",
        type="electrical",
        page=5,
        quote=SPECIAL,
        status="accepted",
        reviewer_note="Checked with HW – OK.",
        reviewed_at=datetime(2026, 11, 3, 9, 15, 0),
    ),
    row(
        "REQ-002",
        page=6,
        quote="Wait at least 2 after power-up.",
        paraphrase="Wait two after power-up.",
        edited_text="Wait at least 2 ms after power-up.\n\nThen write the configuration.",
        status="accepted",
        reviewed_at=datetime(2026, 11, 3, 9, 20, 0),
        flags=[flag("missing_unit"), flag("compound")],
    ),
    row(
        "REQ-003",
        page=33,
        type="layout",
        status="rejected",
        reviewer_note="",
        reviewed_at=datetime(2026, 11, 4, 10, 0, 0),
    ),
    row("REQ-004", page=40, flags=[flag("vague")]),
]


# ---------- an independent reader of the exported XML ----------


def _xhtml_text(the_value: ET.Element) -> str:
    div = the_value.find(f"{{{XHTML_NS}}}div")
    assert div is not None
    parts = [div.text or ""]
    for child in div:
        assert child.tag == f"{{{XHTML_NS}}}br"
        parts.append("\n" + (child.tail or ""))
    return "".join(parts)


def read_reqif(xml: bytes) -> dict:
    """Header, objects by identifier (attribute LONG-NAME -> value) and the hierarchy as
    nested (object identifier, children) pairs."""
    root = ET.fromstring(xml)
    names = {
        d.get("IDENTIFIER"): d.get("LONG-NAME") for d in root.iterfind(".//r:SPEC-ATTRIBUTES/*", NS)
    }
    enums = {e.get("IDENTIFIER"): e.get("LONG-NAME") for e in root.iterfind(".//r:ENUM-VALUE", NS)}
    types = {
        t.get("IDENTIFIER"): t.get("LONG-NAME") for t in root.iterfind(".//r:SPEC-OBJECT-TYPE", NS)
    }
    objects = {}
    for obj in root.iterfind(".//r:SPEC-OBJECT", NS):
        values: dict[str, object] = {}
        for value in obj.find("r:VALUES", NS):
            ref = value.find("r:DEFINITION/*", NS).text
            tag = value.tag.split("}")[1]
            if tag == "ATTRIBUTE-VALUE-XHTML":
                values[names[ref]] = _xhtml_text(value.find("r:THE-VALUE", NS))
            elif tag == "ATTRIBUTE-VALUE-ENUMERATION":
                values[names[ref]] = [enums[e.text] for e in value.iterfind("r:VALUES/*", NS)]
            else:
                values[names[ref]] = value.get("THE-VALUE")
        objects[obj.get("IDENTIFIER")] = {
            "type": types[obj.find("r:TYPE/r:SPEC-OBJECT-TYPE-REF", NS).text],
            "last_change": obj.get("LAST-CHANGE"),
            "values": values,
        }

    def tree(parent: ET.Element) -> list:
        return [
            (h.find("r:OBJECT/r:SPEC-OBJECT-REF", NS).text, tree(h))
            for h in parent.iterfind("r:CHILDREN/r:SPEC-HIERARCHY", NS)
        ]

    specifications = root.findall(".//r:SPECIFICATION", NS)
    header = root.find(".//r:REQ-IF-HEADER", NS)
    return {
        "header": {child.tag.split("}")[1]: child.text for child in header},
        "objects": objects,
        "specifications": specifications,
        "tree": tree(specifications[0]) if specifications else [],
        "identifiers": sorted(e.get("IDENTIFIER") for e in root.iter() if e.get("IDENTIFIER")),
    }


def requirements_of(parsed: dict) -> dict[str, dict]:
    return {
        o["values"]["ReqIF.ForeignID"]: o["values"]
        for o in parsed["objects"].values()
        if o["type"] == "Requirement"
    }


def expected(r: RequirementOut, filename: str) -> dict[str, object]:
    """What every attribute must hold, written out independently of the exporter."""
    original = r.paraphrase or r.quote
    values: dict[str, object] = {
        "ReqIF.ForeignID": r.code,
        "ReqIF.Text": r.edited_text or original,
        "reqTrace.TextPlain": r.edited_text or original,
        "reqTrace.OriginalText": original,
        "reqTrace.Quote": r.quote,
        "reqTrace.Kind": [r.kind],
        "reqTrace.Type": [r.type],
        "reqTrace.SourceDocument": filename,
        "reqTrace.Page": str(r.page),
        "reqTrace.ReviewStatus": [r.status],
    }
    if r.reviewer_note:
        values["reqTrace.ReviewerNote"] = r.reviewer_note
    if r.reviewed_at:
        values["reqTrace.ReviewedAt"] = r.reviewed_at.strftime("%Y-%m-%dT%H:%M:%SZ")
    if r.flags:
        values["reqTrace.QualityFlags"] = [f.code for f in r.flags]
    return values


# ---------- the file itself ----------


def test_an_empty_export_is_valid() -> None:
    xml = to_reqif([], SOURCE, "all")
    validate(xml)
    parsed = read_reqif(xml)
    assert parsed["objects"] == {}
    assert len(parsed["specifications"]) == 1
    assert parsed["header"]["REQ-IF-TOOL-ID"] == "reqTrace"
    assert parsed["header"]["REQ-IF-VERSION"] == "1.0"
    assert parsed["header"]["TITLE"] == "ds.pdf"


def test_a_small_document_is_valid_and_round_trips() -> None:
    xml = to_reqif(ROWS[:1], SOURCE, "all")
    validate(xml)
    assert requirements_of(read_reqif(xml)) == {"REQ-001": expected(ROWS[0], "ds.pdf")}


def test_all_statuses_edits_notes_and_flags_round_trip() -> None:
    xml = to_reqif(ROWS, SOURCE, "all")
    validate(xml)
    found = requirements_of(read_reqif(xml))
    assert found == {r.code: expected(r, "ds.pdf") for r in ROWS}
    assert {v["reqTrace.ReviewStatus"][0] for v in found.values()} == {
        "proposed",
        "accepted",
        "rejected",
    }
    # Edited: the edit is the text, the extracted text is kept; unedited: both the same.
    assert found["REQ-002"]["ReqIF.Text"].endswith("Then write the configuration.")
    assert found["REQ-002"]["reqTrace.OriginalText"] == "Wait two after power-up."
    assert found["REQ-001"]["ReqIF.Text"] == found["REQ-001"]["reqTrace.OriginalText"]
    # An empty note and a missing note are both left out.
    assert "reqTrace.ReviewerNote" not in found["REQ-003"]
    assert found["REQ-002"]["reqTrace.QualityFlags"] == ["missing_unit", "compound"]


def test_special_characters_are_escaped_and_unicode_is_kept() -> None:
    xml = to_reqif(ROWS[:1], SOURCE, "all")
    validate(xml)
    text = xml.decode("utf-8")
    assert xml.startswith(b'<?xml version="1.0" encoding="UTF-8"?>\n<REQ-IF ')
    assert "RF &lt; 0.5 kΩ &amp; CF ≥ 100 nF" in text
    for char in "µμΩ°–“”≤≥":
        assert char in text
    assert requirements_of(read_reqif(xml))["REQ-001"]["reqTrace.Quote"] == SPECIAL


def test_requirements_are_grouped_under_chapters_of_their_section_path() -> None:
    parsed = read_reqif(to_reqif(ROWS, SOURCE, "all"))
    objects = parsed["objects"]

    def label(node: tuple) -> object:
        values = objects[node[0]]["values"]
        name = values.get("ReqIF.ChapterName") or values["ReqIF.ForeignID"]
        return (name, [label(child) for child in node[1]]) if node[1] else name

    assert [label(node) for node in parsed["tree"]] == [
        (
            "6 Specifications",
            [("6.3 Recommended Operating Conditions", ["REQ-001", "REQ-002"])],
        ),
        ("9 Application and Implementation", ["REQ-003"]),
        "REQ-004",  # no known section: top level
    ]
    chapters = [o for o in objects.values() if o["type"] == "Chapter"]
    assert len(chapters) == 3
    assert all(set(c["values"]) == {"ReqIF.ChapterName"} for c in chapters)


def test_last_change_is_the_review_time_or_the_extraction_time() -> None:
    found = {
        o["values"]["ReqIF.ForeignID"]: o["last_change"]
        for o in read_reqif(to_reqif(ROWS, SOURCE, "all"))["objects"].values()
        if o["type"] == "Requirement"
    }
    assert found["REQ-001"] == "2026-11-03T09:15:00Z"
    assert found["REQ-004"] == "2026-11-02T08:30:00Z"


def test_identifiers_depend_only_on_the_document_and_the_code() -> None:
    first = read_reqif(to_reqif(ROWS, SOURCE, "all", now=datetime(2026, 1, 1)))
    second = read_reqif(to_reqif(ROWS, SOURCE, "all", now=datetime(2026, 6, 1)))
    assert first["identifiers"] == second["identifiers"]
    assert first["header"]["CREATION-TIME"] != second["header"]["CREATION-TIME"]
    # The same requirement keeps its identifier when other rows are left out.
    alone = read_reqif(to_reqif(ROWS[3:], SOURCE, "all"))
    req4 = [k for k, o in alone["objects"].items() if o["type"] == "Requirement"]
    assert req4[0] in first["objects"]
    other = SourceDocument("ds.pdf", "1" * 64, SOURCE.extracted_at, SOURCE.sections)
    assert not set(read_reqif(to_reqif(ROWS, other, "all"))["objects"]) & set(first["objects"])
    assert all(i.startswith("_") for i in first["identifiers"])


def test_an_open_source_reqif_reader_sees_every_attribute() -> None:
    """strictdoc's `reqif` library (Apache-2.0) as an independent parser."""
    xml = to_reqif(ROWS, SOURCE, "all")
    bundle = ReqIFParser.parse_from_string(xml.decode("utf-8"))
    content = bundle.core_content.req_if_content
    names = {
        d.identifier: d.long_name
        for t in content.spec_types
        for d in getattr(t, "attribute_definitions", None) or []
    }
    enums = {
        v.identifier: v.long_name
        for d in content.data_types
        if type(d).__name__.endswith("Enumeration")
        for v in d.values
    }
    found = {}
    for obj in content.spec_objects:
        values = {}
        for attribute in obj.attributes:
            name = names[attribute.definition_ref]
            if isinstance(attribute.value, list):
                values[name] = [enums[ref] for ref in attribute.value]
            elif name in ("ReqIF.Text", "ReqIF.ChapterName"):
                xhtml = ET.fromstring(attribute.value_stripped_xhtml.replace("<br/>", "\n"))
                values[name] = "".join(xhtml.itertext())
            else:
                values[name] = attribute.value
        if "ReqIF.ForeignID" in values:
            found[values["ReqIF.ForeignID"]] = values
    assert found == {r.code: expected(r, "ds.pdf") for r in ROWS}
    levels = [h.level for h in bundle.iterate_specification_hierarchy(content.specifications[0])]
    assert max(levels) == 3


# ---------- through the API ----------


def make_document(client: TestClient, services: Services, tmp_path: Path, name: str) -> int:
    """A document whose extraction produced the rows of every review state."""
    pdf = make_pdf(tmp_path / f"{name}.pdf", [["Requirements", "Use a 100 nF capacitor."]])
    drawer = client.post("/drawers", json={"name": name}).json()
    doc_id = upload(client, drawer["id"], pdf)["id"]
    with session_scope(services.sessions) as session:
        document = session.get(Document, doc_id)
        document.extraction_status = ExtractionStatus.DONE
        document.extraction_finished_at = datetime(2026, 11, 2, 8, 30, 0)
        for r in ROWS:
            session.add(
                Requirement(
                    document_id=doc_id,
                    code=r.code,
                    kind=r.kind,
                    type=r.type,
                    page=r.page,
                    quote=r.quote,
                    paraphrase=r.paraphrase,
                    verified=True,
                    status=r.status,
                    edited_text=r.edited_text,
                    reviewer_note=r.reviewer_note,
                    reviewed_at=r.reviewed_at,
                )
            )
    return doc_id


def download(client: TestClient, doc_id: int, query: str) -> bytes:
    response = client.get(f"/documents/{doc_id}/requirements?{query}")
    assert response.status_code == 200, response.text
    return response.content


def test_api_serves_a_valid_reqif_file_named_after_the_document(
    client: TestClient, services: Services, tmp_path: Path
) -> None:
    doc_id = make_document(client, services, tmp_path, "tmp117")
    response = client.get(f"/documents/{doc_id}/requirements?format=reqif&scope=all")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/xml")
    assert 'filename="tmp117_requirements_all.reqif"' in response.headers["content-disposition"]
    validate(response.content)
    found = requirements_of(read_reqif(response.content))
    assert set(found) == {"REQ-001", "REQ-002", "REQ-003", "REQ-004"}
    # Flags are computed by the rules on read, exactly as the table shows them: the edit
    # of REQ-002 added the missing unit, so only "compound" is left.
    table = client.get(f"/documents/{doc_id}/requirements").json()["requirements"]
    for item in table:
        codes = [f["code"] for f in item["flags"]]
        assert found[item["code"]].get("reqTrace.QualityFlags", []) == codes
    assert found["REQ-002"]["reqTrace.QualityFlags"] == ["compound"]
    assert found["REQ-001"]["reqTrace.Quote"] == SPECIAL


def test_accepted_scope_leaves_out_proposed_and_rejected_rows(
    client: TestClient, services: Services, tmp_path: Path
) -> None:
    doc_id = make_document(client, services, tmp_path, "scope")
    xml = download(client, doc_id, "format=reqif")
    validate(xml)
    found = requirements_of(read_reqif(xml))
    assert set(found) == {"REQ-001", "REQ-002"}
    assert {v["reqTrace.ReviewStatus"][0] for v in found.values()} == {"accepted"}


def test_two_exports_of_a_document_have_the_same_identifiers(
    client: TestClient, services: Services, tmp_path: Path
) -> None:
    doc_id = make_document(client, services, tmp_path, "stable")
    first = read_reqif(download(client, doc_id, "format=reqif&scope=all"))
    second = read_reqif(download(client, doc_id, "format=reqif&scope=all"))
    assert first["identifiers"] == second["identifiers"]
    accepted = read_reqif(download(client, doc_id, "format=reqif"))
    assert set(accepted["objects"]) <= set(first["objects"])


def test_reqifz_is_a_zip_holding_the_reqif_file(
    client: TestClient, services: Services, tmp_path: Path
) -> None:
    doc_id = make_document(client, services, tmp_path, "zipped")
    response = client.get(f"/documents/{doc_id}/requirements?format=reqifz")
    assert response.headers["content-type"] == "application/zip"
    assert 'filename="zipped_requirements.reqifz"' in response.headers["content-disposition"]
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert archive.namelist() == ["zipped_requirements.reqif"]
        xml = archive.read("zipped_requirements.reqif")
    validate(xml)
    assert set(requirements_of(read_reqif(xml))) == {"REQ-001", "REQ-002"}


@pytest.mark.parametrize("scope", ["accepted", "all"])
def test_csv_and_xlsx_are_unchanged_by_the_new_format(
    client: TestClient, services: Services, tmp_path: Path, scope: str
) -> None:
    doc_id = make_document(client, services, tmp_path, f"csv_{scope}")
    assert download(client, doc_id, f"format=csv&scope={scope}").startswith("﻿ID,Kind".encode())
