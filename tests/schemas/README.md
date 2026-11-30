# ReqIF 1.2 schema files for the tests

`tests/test_reqif.py` validates every exported file against the official ReqIF 1.2 XML
schema, fully offline: `tests/reqif_schema.py` maps each schema URL to the local file
with the same name and parses with `no_network=True`.

```bash
python -m tests.schemas.fetch_reqif           # download the OMG files, verify every file
python -m tests.schemas.fetch_reqif --verify  # verify only
```

Without the OMG files the schema tests are skipped with a message. CI downloads them
(cached) and sets `REQIF_SCHEMA_REQUIRED=1`, so there a missing file is a failure.

## OMG files: downloaded, not committed

| File | URL | Version |
|---|---|---|
| `reqif.xsd` | https://www.omg.org/spec/ReqIF/20110401/reqif.xsd | ReqIF 1.2 (formal/16-07-01); the schema is unchanged since 1.0.1 |
| `driver.xsd` | https://www.omg.org/spec/ReqIF/20110402/driver.xsd | the XHTML driver ReqIF uses |

The files carry no licence or copyright notice. The only terms are those of the
specification ("Use of specification – terms, conditions & notices") and of the OMG web
site, and neither clearly allows redistributing the files in a repository. So they are
downloaded into `reqif/omg/` (git-ignored) and checked against the SHA-256 values in
`fetch_reqif.py`.

## W3C files: committed in `reqif/w3c/`

`xml.xsd` (http://www.w3.org/2001/xml.xsd) and 19 XHTML Modularization 1.1 schema modules
from http://www.w3.org/TR/xhtml-modularization/SCHEMA/ (revision of 2018-03-20), the ones
`driver.xsd` imports and includes, plus `xhtml-copyright-1.xsd`, which holds their
licence:

> Permission to use, copy, modify and distribute the XHTML Schema modules and their
> accompanying xs:documentation for any purpose and without fee is hereby granted in
> perpetuity, provided that the above copyright notice and this paragraph appear in all
> copies.

The files are unmodified (`.gitattributes` keeps them byte for byte; `fetch_reqif.py`
checks their SHA-256). `xml.xsd` has no notice of its own; it is published by W3C under
the W3C Software and Document License (https://www.w3.org/copyright/software-license/),
which allows copying and redistribution with the notice.
