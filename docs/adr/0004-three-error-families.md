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
- A caller bug in `tuskpy.protocol` or the server, for example a call in the wrong order, raises the Python built-in `RuntimeError`. It is not in one of the three families. The bytes and the SQL can be correct, and only a change to the calling code fixes the bug. Example: `StreamDecoder.feed()` after `end_of_stream()` raises `RuntimeError("feed() after end_of_stream()")` (issue #41). This rule does not change the `InterfaceError` rule above. `InterfaceError` is a PEP 249 rule at the public boundary of the tuskpy API.
- Incomplete bytes are a **wire encoding error**, not a caller bug, also when the caller gives them to `decode` or `decode_startup`. The bytes cannot become a **protocol message**. The **wire encoding** cannot tell a caller that slices the bytes wrong from a peer that sends a wrong length (issue #44).

## Considered options

- **One `TuskpyError` root for all three families.** Rejected. It needs a module that the client side and the server side both import, outside the wire protocol. Also, no caller catches "any tuskpy error" across the families.
- **`WireEncodingError` as a subclass of `ValueError`.** Rejected. `UnicodeEncodeError` and `UnicodeDecodeError` are also `ValueError`. Then `except ValueError` catches a text codec bug as a wire encoding error, and the **backend** answers a bug with a protocol message. An incomplete message is also missing data, not a bad value.
- **The name `ProtocolError`.** Rejected. "Wire protocol" is ambiguous in `CONTEXT.md`. The name `EncodingError` is too close to the text codec errors.
- **`WireEncodeError` and `WireDecodeError` now.** Rejected. No caller needs the direction yet.
- **`SqlError` in `tuskpy.server.types`.** Rejected. `types` holds types and values. An error is neither.
- **`WireEncodingError` for a caller bug.** Rejected. A **wire encoding error** means that bytes cannot become a **protocol message**, or back. After a caller bug, the bytes can be correct. The **backend** logs a **wire encoding error** at the end of the stream as a **frontend** problem, so a **backend** bug then looks like a bad **frontend**.
- **A new class for a caller bug, for example `StreamClosedError`.** Rejected. No caller catches it. The only fix is to change the calling code. We add a class only when a caller must handle one case alone.
- **`ValueError` for a caller bug.** Rejected. The argument is not the problem. The state of the object is the problem, and `RuntimeError` is the Python class for that.
- **`RuntimeError` for `decode` with incomplete bytes.** Rejected. `TuskpyEncoding` has no state, so the state of the object is not the problem. The same bytes can come from a bad peer.
- **Only `ProgrammingError` and `NotSupportedError` in the tuskpy API.** Rejected. The module then does not follow PEP 249, and the dialect can break.

## Consequences

- PostgreSQL drivers choose the DB-API class from the SQLSTATE class (for example, `22xxx` gives `DataError`). The walking skeleton (PRD #19) maps every `ErrorResponse` to `ProgrammingError`. A later issue can change this.
- The PR that adds `tuskpy.server.errors` also adds it to contract 2 in `pyproject.toml`.
