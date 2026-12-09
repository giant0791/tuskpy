# The startup phase has its own entry points

A `StartupMessage` has no type byte, so the bytes cannot tell a **wire encoding** that it reads one. The caller knows: the **frontend** and the **backend** both know when the **startup phase** runs. So each **wire encoding** has a second pair of methods, `encode_startup` and `decode_startup`, next to `encode` and `decode`. PostgreSQL does the same: `ProcessStartupPacket` runs before `PostgresMain`, and the control flow holds the phase.

## Rules

- `decode(data) -> Message` reads typed messages only. `Message` does not include `StartupMessage`.
- `decode_startup(data) -> StartupMessage` reads the first message of a connection. The name follows the phase, not the message. When `CancelRequest` or `SSLRequest` arrives, the return type grows and the name stays.
- `StartupMessage` keeps the v3 fields: `protocol_version: int` and `parameters: tuple[tuple[str, str], ...]`, in wire order.
- The **wire encoding** checks structure, and the **backend** checks meaning:
  - `decode_startup` rejects a major protocol version that is not 3, because the major version selects the layout of the bytes.
  - The **backend** decides on the minor version, a missing `user`, an empty parameter list, and repeated names.

## Considered options

- **A type byte for `StartupMessage` in the tuskpy encoding.** Rejected. The **tuskpy encoding** can add one, but the **PostgreSQL v3 encoding** cannot. At the change, the backend message loop then must start to tell the encoding the phase. ADR 0003 says that the change does not touch the backend message loop.
- **Guess the message from the first bytes.** Rejected. A length can start with any byte, for example `0x51` (`Q`).
- **One `encode` for all messages.** Rejected. The `StartupMessage` frame has no type byte, so `encode` needs an early return. The symmetric pair lets `ty` reject `encode(StartupMessage(...))` and `encode_startup(Query(...))`.
- **A strict version check (only 196608 = 3.0).** Rejected. It puts a server policy in the **wire encoding**. PostgreSQL 18 accepts 3.2 and negotiates the minor version.
- **A missing `user` as a wire encoding error.** Rejected. PostgreSQL reports it as `28000` invalid_authorization_specification, not `08P01` protocol_violation. Also, the tuple of pairs cannot carry the rule, so `encode_startup` and `decode_startup` must both check it.

## Consequences

- The socket reader of the **backend** also knows the phase. In the **startup phase**, it reads a 4-byte header, not a 5-byte header.
- A `StartupMessage` with a major version that is not 3 (for example, the cancel code 80877102) gives a **wire encoding error** until `CancelRequest` arrives.
