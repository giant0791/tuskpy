# tuskpy

A PostgreSQL-compatible database engine in Python, built for learning. This file defines the project vocabulary.

## Language

### Processes and clients

**Frontend**:
A client program that sends SQL to tuskpy and shows the results, such as the tuskpy CLI or the tuskpy API.
_Avoid_: client (when you mean a tuskpy program), UI

**Postmaster**:
The server process that accepts each new connection and starts one **backend** for it.
_Avoid_: listener, supervisor, main server

**Backend**:
The server process that serves exactly one connection, from startup to disconnect.
_Avoid_: worker, session process, child

**Shared memory**:
The memory that the **postmaster** creates before it starts any **backend**, and that all **backends** use for the state they share.
_Avoid_: global state, shared cache

### Wire protocol

**Protocol message**:
One typed message between a **frontend** and a **backend**, with the same types, fields, and flow as PostgreSQL protocol v3.
_Avoid_: packet, frame, request (when you mean one message)

**Wire encoding**:
The rule that turns a **protocol message** into bytes on the socket and back.
_Avoid_: wire protocol (when you mean only the byte format), serialization format

**tuskpy encoding**:
The **wire encoding** of tuskpy. It is the tuskpy implementation of the **PostgreSQL v3 encoding**, for the subset of **protocol messages** that tuskpy has. It is not a dialect.
_Avoid_: custom protocol, JSON protocol, tuskpy dialect

**PostgreSQL v3 encoding**:
The binary **wire encoding** of PostgreSQL protocol v3, as the PostgreSQL docs define it. `psql` and `psycopg` use it. It is the reference for the **tuskpy encoding**.
_Avoid_: Postgres format, native protocol

**Stream decoder**:
The part of the **wire encoding** that takes the bytes of one connection in chunks of any size and gives complete **protocol messages**, in order. It reads only bytes that the caller gives it. It never reads a socket.
_Avoid_: framer, message reader, parser

**Startup phase**:
The first part of a connection, before the **backend** reads typed **protocol messages**. In this phase, the **backend** reads a `StartupMessage`, which has no type byte. The **frontend** and the **backend** both know the phase. The bytes do not tell it.
_Avoid_: handshake, startup packet

**Wire encoding error**:
The error when a **wire encoding** cannot turn a **protocol message** into bytes, or cannot turn bytes into a **protocol message**.
_Avoid_: protocol error, encoding error (when you mean a text codec error)

### SQL processing

**SQL compiler**:
The component that turns SQL text into a **syntax tree**. It covers the lexer and the parser only.
_Avoid_: SQL front end, query compiler

**Syntax tree**:
The tree that the **SQL compiler** produces from one SQL statement, before name resolution.
_Avoid_: parse tree, AST (when you mean the resolved form)

**SQL error**:
The error when the server cannot run one SQL statement. It has a SQLSTATE code and a message. The **backend** sends it to the **frontend** as an `ErrorResponse`.
_Avoid_: query error, compile error (when you mean any SQL error)

## Relationships

- A **frontend** opens one connection to the **postmaster**.
- The **postmaster** starts one **backend** for each connection.
- One **backend** serves exactly one connection.
- All **backends** share the buffer pool, the lock table, the transaction table, and the WAL buffers through **shared memory**. They share no other state.
- A **frontend** and a **backend** exchange **protocol messages**. One **wire encoding** turns each message into bytes.
- The **wire encoding** is a separate layer. The **frontend** and the **backend** use **protocol messages**, never bytes.
- The **backend** reads bytes from the socket and gives them to a **stream decoder**. The **stream decoder** uses the **wire encoding** to turn the bytes of each message into a **protocol message**.
- tuskpy has one **wire encoding**, the **tuskpy encoding**. A new **protocol message** goes into the **tuskpy encoding**.
- A connection starts with the **startup phase**. The **frontend** sends one `StartupMessage`. After it, all **protocol messages** have a type byte.
- The **wire encoding** checks the structure of the bytes. The **backend** checks the meaning, for example a missing `user` or an unknown minor protocol version.
- The **SQL compiler** produces one **syntax tree** for each SQL statement.
- Name resolution and planning take a **syntax tree** as input. They are not part of the **SQL compiler**.

## Example dialogue

> **Dev:** "Does the **SQL compiler** check that the table `users` exists?"
> **Domain expert:** "No. The **SQL compiler** only turns text into a **syntax tree**. Name resolution checks the table, later in the engine."

## Flagged ambiguities

- "Wire protocol" can mean the message set or the byte format. Resolved: the message set is the **protocol messages**, and the byte format is the **wire encoding**.
- "tuskpy encoding" and "PostgreSQL v3 encoding" can look like two byte formats. Resolved: they have the same bytes. The **PostgreSQL v3 encoding** is the reference, and the **tuskpy encoding** is the tuskpy implementation of a subset of it (ADR 0006).
- "SQL compiler" can mean text → syntax tree, text → resolved tree, or text → plan. Resolved: it means text → **syntax tree** only.
