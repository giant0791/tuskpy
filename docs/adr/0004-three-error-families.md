# Three error families with no shared root

tuskpy has three error families. Each family lives in the package where its errors start, and no family inherits from another. The import contracts in ADR 0002 do not let the client side and the server side share code, except the wire protocol. Also, each family has a different reader: a **wire encoding** reads a **wire encoding error**, the **backend** reads a **SQL error**, and a Python user reads a DB-API error.

| Family | Class | Package | Data |
|---|---|---|---|
| **Wire encoding error** | `WireEncodingError(Exception)` | `tuskpy.protocol` (`errors.py`) | message text |
| **SQL error** | `SqlError(Exception)` | `tuskpy.server.errors` | SQLSTATE code and message |
| DB-API error | the full PEP 249 set | `tuskpy.client.api` (`errors.py`) | message, and an optional SQLSTATE on `DatabaseError` |

## Rules

- `WireEncodingError` is one class for encode and decode, with no subclasses. We add a subclass only when a caller must handle one case alone.
- `tuskpy.server.errors` is the lowest step of the server ladder, below `types`. All server packages can import it, and it imports no server package. A server package that is not on the ladder has no import constraint, so `errors` must be on it.
- The tuskpy API defines all PEP 249 classes, with the PEP 249 names and parents. PEP 249 requires all of them, and the SQLAlchemy dialect reads them from the DB-API module.
- A **SQL error** crosses the wire only as an `ErrorResponse`, never as an exception.
- The tuskpy API translates at its public boundary, and it always chains with `raise ... from err`:
  - `ErrorResponse` gives `ProgrammingError`, with the message and the SQLSTATE.
  - `WireEncodingError` and "no server on the port" give `OperationalError`.
  - An operation on a closed connection or cursor gives `InterfaceError`.
  - `commit()` and `rollback()` give `NotSupportedError`.
- Message text: lowercase, no period, the bad value last with `!r`, for example `transaction status must be 1 byte: 'IT'`. A type byte shows as a character: `unknown message type: 'c'`. The text uses the PostgreSQL field name in words, not the Python attribute name.

## Considered options

- **One `TuskpyError` root for all three families.** Rejected. It needs a module that the client side and the server side both import, outside the wire protocol. Also, no caller catches "any tuskpy error" across the families.
- **`WireEncodingError` as a subclass of `ValueError`.** Rejected. `UnicodeEncodeError` and `UnicodeDecodeError` are also `ValueError`. Then `except ValueError` catches a text codec bug as a wire encoding error, and the **backend** answers a bug with a protocol message. An incomplete message is also missing data, not a bad value.
- **The name `ProtocolError`.** Rejected. "Wire protocol" is ambiguous in `CONTEXT.md`. The name `EncodingError` is too close to the text codec errors.
- **`WireEncodeError` and `WireDecodeError` now.** Rejected. No caller needs the direction yet.
- **`SqlError` in `tuskpy.server.types`.** Rejected. `types` holds types and values. An error is neither.
- **Only `ProgrammingError` and `NotSupportedError` in the tuskpy API.** Rejected. The module then does not follow PEP 249, and the dialect can break.

## Consequences

- PostgreSQL drivers choose the DB-API class from the SQLSTATE class (for example, `22xxx` gives `DataError`). The walking skeleton (PRD #19) maps every `ErrorResponse` to `ProgrammingError`. A later issue can change this.
- The PR that adds `tuskpy.server.errors` also adds it to contract 2 in `pyproject.toml`.
