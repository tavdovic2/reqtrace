## tmp117_revC.pdf → tmp117.pdf

| Unchanged | Changed | Added | Removed |
|---|---|---|---|
| 65 | 1 | 1 | 6 |

Extraction and comparison took 522 s.

### Changed rows

- REQ-018 (p. 20) → REQ-019 (p. 20), wording

### Added rows

- REQ-001 (p. 4): ADD0 4 C1 I Address select. Connect to GND, V+, SDA, or SCL.

### Removed rows

- REQ-019 (p. 21): To communicate with the TMP117, the master must first address slave devices through an add
- REQ-020 (p. 21): Every write operation to the TMP117 requires a value for the pointer register.
- REQ-021 (p. 21): To change the register pointer for a read operation, a new value must be written to the po
- REQ-022 (p. 21): No additional data is required.
- REQ-024 (p. 22) (closest: REQ-022): Start Data Transfer: A change in the state of the SDA line from high to low when the SCL l
- REQ-028 (p. 22): Write Word Command Timing Diagram
