"""Offline validation against the official ReqIF 1.2 XML schema.

The schema imports W3C files by their http URLs. A resolver maps every URL to the local
copy with the same file name in tests/schemas/reqif/{omg,w3c}, and the parsers are built
with `no_network=True`, so validation never reaches the network: a file that is not
there locally makes compilation fail instead of being downloaded.

The OMG files are not committed (see tests/schemas/README.md). Without them the schema
tests are skipped with a message, unless REQIF_SCHEMA_REQUIRED=1 (set in CI), where a
missing file is a failure.
"""

import os
from functools import cache
from pathlib import Path

import pytest
from lxml import etree

from tests.schemas.fetch_reqif import FILES, OMG_DIR, W3C_DIR

REQIF_XSD = OMG_DIR / "reqif.xsd"
_LOCAL = {item.path.name: item.path for item in FILES}


class _LocalResolver(etree.Resolver):
    def resolve(self, system_url: str, public_id: str, context: object) -> object:
        name = system_url.replace("\\", "/").rsplit("/", 1)[-1]
        path = _LOCAL.get(name)
        if path is None or not path.exists():
            raise LookupError(f"No local copy of {system_url} for offline validation.")
        return self.resolve_filename(str(path), context)


def _parser() -> etree.XMLParser:
    parser = etree.XMLParser(no_network=True, resolve_entities=False)
    parser.resolvers.add(_LocalResolver())
    return parser


def missing_files() -> list[Path]:
    return [item.path for item in FILES if not item.path.exists()]


@cache
def schema() -> etree.XMLSchema:
    missing = missing_files()
    if missing:
        message = (
            f"ReqIF schema files missing ({', '.join(p.name for p in missing)}); "
            "run `python -m tests.schemas.fetch_reqif` to download the OMG files."
        )
        if os.environ.get("REQIF_SCHEMA_REQUIRED") == "1":
            pytest.fail(message)
        pytest.skip(message)
    document = etree.parse(str(REQIF_XSD), _parser())
    return etree.XMLSchema(document)


def validate(xml: bytes) -> None:
    """Fail with every schema error if `xml` is not a valid ReqIF 1.2 document."""
    xsd = schema()
    document = etree.fromstring(xml, _parser())
    if not xsd.validate(document):
        errors = "\n".join(f"line {e.line}: {e.message}" for e in xsd.error_log)
        pytest.fail(f"ReqIF file does not validate:\n{errors}")


__all__ = ["W3C_DIR", "missing_files", "schema", "validate"]
