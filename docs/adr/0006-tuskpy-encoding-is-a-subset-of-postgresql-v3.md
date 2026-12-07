# The tuskpy encoding is the PostgreSQL v3 encoding for a subset of the messages

This ADR supersedes ADR 0003.

ADR 0003 planned a **wire encoding** that tuskpy designs itself, and a later change to the **PostgreSQL v3 encoding**. In issue #22, each **protocol message** of the **tuskpy encoding** got the bytes of the PostgreSQL v3 encoding. The tests prove it: each test with the name `test_<message>_has_the_postgresql_bytes_...` compares the bytes with the bytes in the PostgreSQL docs. So the tuskpy encoding is not a dialect. It is a subset. It is the tuskpy implementation of the PostgreSQL v3 encoding, for the protocol messages that tuskpy has today. tuskpy has one wire encoding, and no second wire encoding comes later.

## Rules

- For each protocol message that it has, the tuskpy encoding writes and reads the bytes that the PostgreSQL docs ("Message Formats") give.
- The tuskpy encoding adds no message type, no field, and no byte that PostgreSQL does not have.
- A new protocol message (for example `ParameterStatus`) goes into the tuskpy encoding. It does not start a new wire encoding.
- The wire encoding stays a separate layer. The **frontend** and the **backend** use protocol messages, never bytes. A test of a message then needs no socket: the tests of issue #22 give a dataclass or bytes to `encode` or `decode` and check the result.

## Considered options

- **Keep ADR 0003: a tuskpy byte format first, the PostgreSQL v3 encoding later.** Rejected. The code already writes the PostgreSQL bytes. A second format means a second implementation of issue #22, and it teaches nothing that the first one does not.
- **Rename the term and the class `TuskpyEncoding` to "PostgreSQL v3 encoding".** Rejected. The two terms now name two things: the PostgreSQL v3 encoding is the reference, and the tuskpy encoding is the implementation of a subset. The rename also changes about 75 lines outside the scope of issue #22.
- **Remove the layer, and let the backend message loop read and write bytes.** Rejected. Each test of a message then needs a socket or a fake socket.

## Consequences

- `psql` and `psycopg` cannot connect until the missing protocol messages arrive, for example `SSLRequest`, password authentication, `ParameterStatus`, `BackendKeyData`, and `Parse`, `Bind`, `Execute`, `Sync`. Until then, the tuskpy API is the only test client. This does not change from ADR 0003.
- gRPC stays out of scope, as ADR 0003 says.
- ADR 0005 rejects a type byte for `StartupMessage` and says that the tuskpy encoding can add one. After this ADR, it cannot: a type byte that PostgreSQL does not have makes a dialect. The decision of ADR 0005 does not change.
- PostgreSQL changes only the minor protocol version today (3.2 in PostgreSQL 18). If a new major version comes, `decode_startup` already rejects it (ADR 0005).
