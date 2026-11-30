"""Download the OMG ReqIF 1.2 schema files for the schema tests, and verify them.

The OMG files (reqif.xsd, driver.xsd) carry no licence of their own and OMG's terms do
not clearly allow redistributing them, so they are not committed: this script downloads
them into tests/schemas/reqif/omg/ (git-ignored) and checks their SHA-256. The W3C XHTML
modules and xml.xsd they import are committed in tests/schemas/reqif/w3c/ (see the README
there); this script verifies them too.

Usage:
    python -m tests.schemas.fetch_reqif           # download what is missing, verify all
    python -m tests.schemas.fetch_reqif --verify  # only verify
"""

import argparse
import hashlib
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path

SCHEMA_DIR = Path(__file__).parent / "reqif"
OMG_DIR = SCHEMA_DIR / "omg"
W3C_DIR = SCHEMA_DIR / "w3c"

XHTML_MODULES = "http://www.w3.org/TR/xhtml-modularization/SCHEMA/"


@dataclass(frozen=True)
class SchemaFile:
    url: str
    path: Path
    sha256: str
    downloaded: bool  # False: committed to the repository


def _w3c(name: str, sha256: str) -> SchemaFile:
    return SchemaFile(XHTML_MODULES + name, W3C_DIR / name, sha256, downloaded=False)


FILES = [
    SchemaFile(
        "https://www.omg.org/spec/ReqIF/20110401/reqif.xsd",
        OMG_DIR / "reqif.xsd",
        "9243f345540f25db3b53403da9ad9cd4744277ef01492ac3589937f533ba94c0",
        downloaded=True,
    ),
    SchemaFile(
        "https://www.omg.org/spec/ReqIF/20110402/driver.xsd",
        OMG_DIR / "driver.xsd",
        "4995bc97cf0a9b8462ca295006dd54d9a85fb820cf9fd6e134a51743fc44effd",
        downloaded=True,
    ),
    SchemaFile(
        "http://www.w3.org/2001/xml.xsd",
        W3C_DIR / "xml.xsd",
        "61960fb3131e38022caad5360e2f33a3382578ab3c80cd58bd74320ede61b20c",
        downloaded=False,
    ),
    *(
        _w3c(f"xhtml-{name}-1.xsd", sha256)
        for name, sha256 in (
            ("attribs", "ab0c593a06a60a5fee2b77ec9283394a3974079b75589ced177944e627f4083e"),
            ("blkphras", "34479ecd862fea5ed1d8eb2c561bc5fcb75ee0443046aead242a123b5cff49e3"),
            ("blkpres", "4f40e2d55ea57a7356d638d6b562f828e33fc7804002cf26823259f3f5e95e67"),
            ("blkstruct", "080afe0ce1da906020e53d9385151790416a8255f5a1f6b1757c02ecb8edecfa"),
            ("copyright", "4230a580d971a628598175c1b4ec9a7eb718e498bc8de581224651d48b2a478f"),
            ("datatypes", "cb5a32da43a65d91cf7ee6a42cc47a8ff70796256587884b7bac9d1444938fd7"),
            ("edit", "d7b2af85393f31c8a0325ffbfea351e80929af0824e3f2eaf26e2b34d1c0196d"),
            ("framework", "425afbe531545f084783a077b2dcb44b09f23ba36536c3547a70ef100a6dd02d"),
            ("hypertext", "88344fdf2a127ae4449d7b6c813f8b755ca6eb71c8583a50f6012e2459cf7e30"),
            ("inlphras", "3e5234930694552e6f69f4c133ba57db24944e4bb346169ad5718182e8aec07c"),
            ("inlpres", "0ee7157cf3f99900d15a3a1a4b8daf50876623631e3cab145710b0eda6423541"),
            ("inlstruct", "ec861146ae81ad25331130865513951aef1852f2952f7b4604ca3456f9da97cc"),
            ("inlstyle", "764b9e6edf496f348449727610d7d19ec24b1027bacc352636200db7976a06c5"),
            ("list", "74bd94dcdbc889e2006fa354c27b85b3ee0e8e06069827c4db796c060b96b4a1"),
            ("object", "4862dd0a3ab00eb5cd5c29a46736f89461b822f074d743d3faa3d6c8a200cbdb"),
            ("param", "99d1df8882159a1ec923b064450e207ce03443b621045d438faa654e402820e3"),
            ("pres", "1bcde28585c9372b8cdbb2dc8c44b4f04e798446df415d6f6e494ce1e531791e"),
            ("table", "11b510f8a116b937b20b13339fbf33bbc9bc133e917ee3df4f3b5abba3f63fc2"),
            ("text", "527da2d8384ea77159648dc85e81703d402b9dbe5ae099816c61ff9994a3ca5d"),
        )
    ),
]


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def download(item: SchemaFile) -> None:
    request = urllib.request.Request(item.url, headers={"User-Agent": "reqtrace-tests"})
    with urllib.request.urlopen(request, timeout=60) as response:
        data = response.read()
    digest = hashlib.sha256(data).hexdigest()
    if digest != item.sha256:
        raise SystemExit(f"{item.url}: SHA-256 {digest}, expected {item.sha256}; not saved.")
    item.path.parent.mkdir(parents=True, exist_ok=True)
    item.path.write_bytes(data)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--verify", action="store_true", help="only verify, never download")
    args = parser.parse_args(argv)
    failed = False
    for item in FILES:
        if not item.path.exists():
            if args.verify or not item.downloaded:
                print(f"missing: {item.path}")
                failed = True
                continue
            download(item)
            print(f"downloaded: {item.url}")
        digest = sha256_of(item.path)
        if digest != item.sha256:
            print(f"wrong SHA-256: {item.path} ({digest})")
            failed = True
    print("ReqIF schema files: " + ("NOT OK" if failed else "OK"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
