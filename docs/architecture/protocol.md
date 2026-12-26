# Wire protocol: the tuskpy encoding

The **tuskpy encoding** turns a **protocol message** into bytes and back. It writes the bytes of the **PostgreSQL v3 encoding**, for the subset of protocol messages that tuskpy has. It is not a dialect: see [ADR 0006](../adr/0006-tuskpy-encoding-is-a-subset-of-postgresql-v3.md). The reference for all bytes is the PostgreSQL documentation, [Message Formats](https://www.postgresql.org/docs/current/protocol-message-formats.html).

This page gives the layout of each message that tuskpy has, with a real example. Each example is a doctest: `pytest` runs it, so the page and the code cannot drift apart.

## Common parts

### The frame

Each message, except `StartupMessage`, starts with a header of 5 bytes:

| Position | Size | Content |
|---|---|---|
| 0 | 1 | Type byte. One ASCII character, for example `Q` (`0x51`) for `Query`. |
| 1 | 4 | Length, Int32. It counts itself and the payload. It does not count the type byte. |
| 5 | length − 4 | Payload. The layout depends on the type byte. |

So a message has `1 + length` bytes. A message with no payload (`Terminate`) has the length 4.

### Incomplete bytes

`decode` and `decode_startup` take the bytes of one complete message. If the bytes end too early, both raise a `WireEncodingError`, never a Python error such as `struct.error`. See [ADR 0004](../adr/0004-three-error-families.md).

The error text is `<subject> is incomplete: <n> bytes missing`. If the header is incomplete, `<n>` counts only the missing bytes of the header, because the length is not known yet.

| Function | Bytes (hex) | Error text |
|---|---|---|
| `decode` | (empty) | `message header is incomplete: 5 bytes missing` |
| `decode` | `51 00 00` | `Query message header is incomplete: 2 bytes missing` |
| `decode` | `44 00 00 00 06 01` | `DataRow message is incomplete: 1 bytes missing` |
| `decode_startup` | `00 00` | `StartupMessage header is incomplete: 2 bytes missing` |
| `decode_startup` | `00 00 00 08` | `StartupMessage is incomplete: 4 bytes missing` |

The functions check the bytes in this order and raise the first error that they find:

1. The type byte. Only `decode` does this check, because a `StartupMessage` has no type byte (see [The startup phase](#the-startup-phase)).
2. The header is complete: 5 bytes for `decode`, 4 bytes for `decode_startup`.
3. The length is in its limits.
4. The message is complete: `1 + length` bytes for `decode`, `length` bytes for `decode_startup`.

The **stream decoder** is different. It takes chunks of any size, so incomplete bytes are not an error before the end of the stream (see [The stream decoder](#the-stream-decoder)).

```pycon
>>> from tuskpy.protocol import TuskpyEncoding
>>> encoding = TuskpyEncoding()
>>> encoding.decode(bytes.fromhex("51 00 00"))
Traceback (most recent call last):
    ...
tuskpy.protocol.errors.WireEncodingError: Query message header is incomplete: 2 bytes missing
>>> encoding.decode(bytes.fromhex("44 00 00 00 06 01"))
Traceback (most recent call last):
    ...
tuskpy.protocol.errors.WireEncodingError: DataRow message is incomplete: 1 bytes missing
>>> encoding.decode_startup(bytes.fromhex("00 00 00 08"))
Traceback (most recent call last):
    ...
tuskpy.protocol.errors.WireEncodingError: StartupMessage is incomplete: 4 bytes missing

```

### The startup phase

`StartupMessage` has no type byte. Its header is the Int32 length only, which counts itself. The **frontend** and the **backend** both know the **startup phase**, so `encode_startup` and `decode_startup` handle this message, not `encode` and `decode`. See [ADR 0005](../adr/0005-startup-phase-has-its-own-entry-points.md).

### Data types

| Type | Size | Encoding |
|---|---|---|
| Byte1 | 1 | One ASCII character. |
| Int16 | 2 | Signed, big-endian. Range −32768 to 32767. |
| Int32 | 4 | Signed, big-endian. Range −2147483648 to 2147483647. |
| String | text + 1 | UTF-8, then one zero byte (`0x00`). The text cannot contain a zero byte. |

### Structure and meaning

The **wire encoding** checks the structure of the bytes. The **backend** checks the meaning. For example, `decode_startup` accepts a `StartupMessage` with no `user`, and the backend rejects it. See [ADR 0005](../adr/0005-startup-phase-has-its-own-entry-points.md).

### What `encode` rejects

`encode` and `encode_startup` reject a message that the wire encoding cannot write. They raise a `WireEncodingError`, never a Python error such as `struct.error` or `UnicodeEncodeError`.

| Case | Messages | Example error text |
|---|---|---|
| A text contains a zero byte | each message with a String | `query string contains a zero byte: 'SELECT\x001'` |
| A text is not UTF-8 (a surrogate) | each message with a String | `query string must be UTF-8: '\ud800'` |
| A parameter name is empty | `StartupMessage` | `parameter name is empty: ''` |
| The transaction status is not exactly 1 ASCII byte | `ReadyForQuery` | `transaction status must be 1 byte: 'IT'` |
| An integer is out of the Int16 or Int32 range | `RowDescription` (each field) | `format code must be an Int16: 32768` |
| A count is out of the Int16 range | `DataRow`, `RowDescription` | `column count must be an Int16: 32768` |
| The protocol version is out of the Int32 range | `StartupMessage` | `protocol version must be an Int32: 2147483648` |

```pycon
>>> from tuskpy.protocol import Query, TuskpyEncoding
>>> TuskpyEncoding().encode(Query("SELECT\x001"))
Traceback (most recent call last):
    ...
tuskpy.protocol.errors.WireEncodingError: query string contains a zero byte: 'SELECT\x001'

```

## Messages

### StartupMessage

The **frontend** sends one `StartupMessage` as the first message of a connection, in the **startup phase**. It has no type byte (see [The startup phase](#the-startup-phase)).

Example: `StartupMessage(196608, (("user", "alice"),))`, 20 bytes.

| Position | Size | Bytes (hex) | Content |
|---|---|---|---|
| 0 | 4 | `00 00 00 14` | Length 20 = 4 (length) + 4 (protocol version) + 5 (name) + 6 (value) + 1 (zero byte). |
| 4 | 4 | `00 03 00 00` | Protocol version 196608, Int32. Major version 3 (`00 03`), minor version 0 (`00 00`). |
| 8 | 4 | `75 73 65 72` | Parameter name `user`, UTF-8. |
| 12 | 1 | `00` | Zero byte. The name ends. |
| 13 | 5 | `61 6c 69 63 65` | Parameter value `alice`, UTF-8. |
| 18 | 1 | `00` | Zero byte. The value ends. |
| 19 | 1 | `00` | Zero byte. The parameter list ends. |

With no type byte, the message has `length` bytes, not `1 + length` bytes. In the example, the length is 20 and the message has 20 bytes.

The protocol version is one Int32 with two parts:

| Bytes (hex) | Part | Value |
|---|---|---|
| `00 03` | Major version, the first 2 bytes. | 3 |
| `00 00` | Minor version, the last 2 bytes. | 0 |

So `00 03 00 00` = 3 × 65536 + 0 = 196608, version 3.0.

The parameter list is pairs of a name (String) and a value (String). One more zero byte ends the list. A parameter name cannot be empty, because its zero byte ends the list (see [What `encode` rejects](#what-encode-rejects)). PostgreSQL knows the names `user`, `database`, `options`, and `replication`, and the names of run-time parameters.

The **wire encoding** checks the structure, and the **backend** checks the meaning (see [ADR 0005](../adr/0005-startup-phase-has-its-own-entry-points.md)):

| Check | Who checks | Why |
|---|---|---|
| The major version is 3 | `decode_startup` | The major version selects the layout of the bytes. |
| The minor version | The **backend** | PostgreSQL accepts a newer minor version and tells the **frontend** the minor version that it has. |
| A `user` parameter is present | The **backend** | PostgreSQL reports a missing `user` as a SQLSTATE `28000` error, not as a protocol error. |

Only `decode_startup` checks the major version. `encode_startup` writes each protocol version in the Int32 range. PostgreSQL also sends `SSLRequest` and `CancelRequest` in this frame, with a special code in place of the protocol version. tuskpy does not have these messages, so `decode_startup` rejects them: their major version is 1234.

```pycon
>>> from tuskpy.protocol import StartupMessage, TuskpyEncoding
>>> encoding = TuskpyEncoding()
>>> data = encoding.encode_startup(StartupMessage(196608, (("user", "alice"),)))
>>> data.hex(" ")
'00 00 00 14 00 03 00 00 75 73 65 72 00 61 6c 69 63 65 00 00'
>>> encoding.decode_startup(data)
StartupMessage(protocol_version=196608, parameters=(('user', 'alice'),))
>>> data = encoding.encode_startup(StartupMessage(4 * 65536, (("user", "alice"),)))
>>> data.hex(" ")
'00 00 00 14 00 04 00 00 75 73 65 72 00 61 6c 69 63 65 00 00'
>>> encoding.decode_startup(data)
Traceback (most recent call last):
    ...
tuskpy.protocol.errors.WireEncodingError: major protocol version is not 3: 4

```

### AuthenticationOk

The **backend** sends `AuthenticationOk` after the `StartupMessage` to tell the **frontend** that authentication is done. Type byte `R`.

Example: `AuthenticationOk()`, 9 bytes.

| Position | Size | Bytes (hex) | Content |
|---|---|---|---|
| 0 | 1 | `52` | Type byte `R`. |
| 1 | 4 | `00 00 00 08` | Length 8 = 4 (length) + 4 (payload). |
| 5 | 4 | `00 00 00 00` | Authentication code 0, Int32. |

```pycon
>>> from tuskpy.protocol import AuthenticationOk, TuskpyEncoding
>>> encoding = TuskpyEncoding()
>>> data = encoding.encode(AuthenticationOk())
>>> data.hex(" ")
'52 00 00 00 08 00 00 00 00'
>>> encoding.decode(data)
AuthenticationOk()

```

### ReadyForQuery

The **backend** sends `ReadyForQuery` whenever it is ready for the next query cycle. It comes once after `AuthenticationOk`, and again at the end of each query cycle, after the last `CommandComplete` or the `ErrorResponse`. Type byte `Z`.

Example: `ReadyForQuery("I")`, 6 bytes.

| Position | Size | Bytes (hex) | Content |
|---|---|---|---|
| 0 | 1 | `5a` | Type byte `Z`. |
| 1 | 4 | `00 00 00 05` | Length 5 = 4 (length) + 1 (payload). |
| 5 | 1 | `49` | Transaction status `I` (idle). |

The transaction status has one of three values:

- `I`: idle. The **backend** is not in a transaction block.
- `T`: the **backend** is in a transaction block.
- `E`: the **backend** is in a failed transaction block. It rejects each query until the block ends.

```pycon
>>> from tuskpy.protocol import ReadyForQuery, TuskpyEncoding
>>> encoding = TuskpyEncoding()
>>> data = encoding.encode(ReadyForQuery("I"))
>>> data.hex(" ")
'5a 00 00 00 05 49'
>>> encoding.decode(data)
ReadyForQuery(transaction_status='I')

```

### Query

The **frontend** sends a `Query` to run one SQL string. Type byte `Q`.

Example: `Query("SELECT 1")`, 14 bytes.

| Position | Size | Bytes (hex) | Content |
|---|---|---|---|
| 0 | 1 | `51` | Type byte `Q`. |
| 1 | 4 | `00 00 00 0d` | Length 13 = 4 (length) + 8 (text) + 1 (zero byte). |
| 5 | 8 | `53 45 4c 45 43 54 20 31` | Query string `SELECT 1`, UTF-8. |
| 13 | 1 | `00` | Zero byte. The query string ends. |

```pycon
>>> from tuskpy.protocol import Query, TuskpyEncoding
>>> encoding = TuskpyEncoding()
>>> data = encoding.encode(Query("SELECT 1"))
>>> data.hex(" ")
'51 00 00 00 0d 53 45 4c 45 43 54 20 31 00'
>>> encoding.decode(data)
Query(query_string='SELECT 1')

```

### RowDescription

The **backend** sends one `RowDescription` for each `SELECT` result, before the `DataRow` messages. It describes the columns. Type byte `T`.

Example: `RowDescription((FieldDescription("?column?", 0, 0, 23, 4, -1, 0),))`, 34 bytes. This is the result of `SELECT 1`: one column, with the value `1` as text.

| Position | Size | Bytes (hex) | Content |
|---|---|---|---|
| 0 | 1 | `54` | Type byte `T`. |
| 1 | 4 | `00 00 00 21` | Length 33 = 4 (length) + 2 (field count) + 27 (field 1). |
| 5 | 2 | `00 01` | Field count 1, Int16. |
| 7 | 8 | `3f 63 6f 6c 75 6d 6e 3f` | Field 1: name `?column?`, UTF-8. |
| 15 | 1 | `00` | Field 1: zero byte. The name ends. |
| 16 | 4 | `00 00 00 00` | Field 1: table OID 0, Int32. The column is not from a table. |
| 20 | 2 | `00 00` | Field 1: column attribute number 0, Int16. The column is not from a table. |
| 22 | 4 | `00 00 00 17` | Field 1: type OID 23, Int32. 23 is `int4`. |
| 26 | 2 | `00 04` | Field 1: type size 4, Int16. |
| 28 | 4 | `ff ff ff ff` | Field 1: type modifier −1, Int32. The type has no modifier. |
| 32 | 2 | `00 00` | Field 1: format code 0, Int16. The values are text. |

Each field description has a name (String), then six integers. The six integers are always 18 bytes. So one field description is the name + 1 (zero byte) + 18 bytes. In the example: 8 + 1 + 18 = 27.

| Part | Type | Content |
|---|---|---|
| Name | String | The column name. `SELECT 1` has no column name, so PostgreSQL uses `?column?`. |
| Table OID | Int32 | The OID of the table of the column, or 0. |
| Column attribute number | Int16 | The number of the column in its table, or 0. |
| Type OID | Int32 | The OID of the data type of the column. |
| Type size | Int16 | The size of the data type in bytes. A negative value means that the size changes from value to value. |
| Type modifier | Int32 | Data for the type, for example `n` in `varchar(n)`. −1 means no modifier. |
| Format code | Int16 | The format of the column values in each `DataRow`: 0 = text, 1 = binary. |

The format code tells the **frontend** how to read each value in a `DataRow`. In the example, the format code is 0, so the `DataRow` value `31` is the text `1`. The **wire encoding** does not check the format code. It checks only the Int16 range.

The field count is an Int16, so a `RowDescription` has at most 32767 fields. Each integer of a field description must be in the range of its type (see [What `encode` rejects](#what-encode-rejects)). `decode` rejects a negative field count, and a field count that does not agree with the field descriptions.

```pycon
>>> from tuskpy.protocol import FieldDescription, RowDescription, TuskpyEncoding
>>> encoding = TuskpyEncoding()
>>> field = FieldDescription("?column?", 0, 0, 23, 4, -1, 0)
>>> data = encoding.encode(RowDescription((field,)))
>>> data.hex(" ")
'54 00 00 00 21 00 01 3f 63 6f 6c 75 6d 6e 3f 00 00 00 00 00 00 00 00 00 00 17 00 04 ff ff ff ff 00 00'
>>> encoding.decode(data)
RowDescription(fields=(FieldDescription(name='?column?', table_oid=0, column_attribute_number=0, type_oid=23, type_size=4, type_modifier=-1, format_code=0),))

```

### DataRow

The **backend** sends one `DataRow` for each row of a `SELECT` result, after the `RowDescription` and before the `CommandComplete`. Type byte `D`.

Example: `DataRow((b"1", None))`, 16 bytes. The row has two columns: the value `1` and a NULL.

| Position | Size | Bytes (hex) | Content |
|---|---|---|---|
| 0 | 1 | `44` | Type byte `D`. |
| 1 | 4 | `00 00 00 0f` | Length 15 = 4 (length) + 2 (column count) + 5 (column 1) + 4 (column 2). |
| 5 | 2 | `00 02` | Column count 2, Int16. |
| 7 | 4 | `00 00 00 01` | Column 1: value length 1, Int32. |
| 11 | 1 | `31` | Column 1: the value, 1 byte. `31` is the text `1`. |
| 12 | 4 | `ff ff ff ff` | Column 2: value length −1, Int32. The value is NULL. |

Each column has a value length and then the value bytes. The value length tells where the value ends, so no zero byte follows the value. A value is bytes, not text, so it can contain a zero byte. The wire encoding does not decode a value: the format of each column is in the [`RowDescription`](#rowdescription).

The value length −1 means NULL. No value bytes follow it. A value length of 0 is not NULL: it is an empty value. `decode` rejects a value length below −1.

The column count is an Int16, so a `DataRow` has at most 32767 columns (see [What `encode` rejects](#what-encode-rejects)).

```pycon
>>> from tuskpy.protocol import DataRow, TuskpyEncoding
>>> encoding = TuskpyEncoding()
>>> data = encoding.encode(DataRow((b"1", None)))
>>> data.hex(" ")
'44 00 00 00 0f 00 02 00 00 00 01 31 ff ff ff ff'
>>> encoding.decode(data)
DataRow(values=(b'1', None))

```

### CommandComplete

The **backend** sends `CommandComplete` after one SQL statement completes with no error. Type byte `C`.

Example: `CommandComplete("SELECT 1")`, 14 bytes.

| Position | Size | Bytes (hex) | Content |
|---|---|---|---|
| 0 | 1 | `43` | Type byte `C`. |
| 1 | 4 | `00 00 00 0d` | Length 13 = 4 (length) + 8 (text) + 1 (zero byte). |
| 5 | 8 | `53 45 4c 45 43 54 20 31` | Command tag `SELECT 1`, UTF-8. `1` is the row count. |
| 13 | 1 | `00` | Zero byte. The command tag ends. |

The command tag is text. The **wire encoding** does not check its form. The form depends on the SQL statement:

| SQL statement | Command tag | `rows` is the number of rows that the statement ... |
|---|---|---|
| `SELECT` | `SELECT rows` | returns |
| `INSERT` | `INSERT 0 rows` | inserts |
| `UPDATE` | `UPDATE rows` | updates |
| `DELETE` | `DELETE rows` | deletes |

The [PostgreSQL docs](https://www.postgresql.org/docs/current/protocol-message-formats.html) give the full list.

```pycon
>>> from tuskpy.protocol import CommandComplete, TuskpyEncoding
>>> encoding = TuskpyEncoding()
>>> data = encoding.encode(CommandComplete("SELECT 1"))
>>> data.hex(" ")
'43 00 00 00 0d 53 45 4c 45 43 54 20 31 00'
>>> encoding.decode(data)
CommandComplete(command_tag='SELECT 1')

```

### ErrorResponse

The **backend** sends `ErrorResponse` when it cannot complete a request, for example a SQL statement with a **SQL error**. In a query cycle, `ErrorResponse` comes in place of `CommandComplete`, and `ReadyForQuery` follows it. Type byte `E`.

Example: `ErrorResponse("ERROR", "ERROR", "22012", "division by zero")`, 45 bytes. PostgreSQL sends this error for `SELECT 1/0`.

| Position | Size | Bytes (hex) | Content |
|---|---|---|---|
| 0 | 1 | `45` | Type byte `E`. |
| 1 | 4 | `00 00 00 2c` | Length 44 = 4 (length) + 7 (field `S`) + 7 (field `V`) + 7 (field `C`) + 18 (field `M`) + 1 (zero byte). |
| 5 | 1 | `53` | Field type `S`, Byte1. The localized severity follows. |
| 6 | 5 | `45 52 52 4f 52` | Text `ERROR`, UTF-8. |
| 11 | 1 | `00` | Zero byte. The text ends. |
| 12 | 1 | `56` | Field type `V`, Byte1. The severity follows. |
| 13 | 5 | `45 52 52 4f 52` | Text `ERROR`, UTF-8. |
| 18 | 1 | `00` | Zero byte. The text ends. |
| 19 | 1 | `43` | Field type `C`, Byte1. The SQLSTATE code follows. |
| 20 | 5 | `32 32 30 31 32` | Text `22012`, UTF-8. |
| 25 | 1 | `00` | Zero byte. The text ends. |
| 26 | 1 | `4d` | Field type `M`, Byte1. The message follows. |
| 27 | 16 | `64 69 76 69 73 69 6f 6e 20 62 79 20 7a 65 72 6f` | Text `division by zero`, UTF-8. |
| 43 | 1 | `00` | Zero byte. The text ends. |
| 44 | 1 | `00` | Zero byte. The field list ends. |

The payload is a list of fields. Each field is a field type (Byte1), then a text (String). One more zero byte ends the list. tuskpy has four field types:

| Field type | Content |
|---|---|
| `S` | The severity, for example `ERROR` or `FATAL`. PostgreSQL can translate it. |
| `V` | The severity, never translated. |
| `C` | The SQLSTATE code. Use it, not the message, to identify the error. |
| `M` | The message, in one short line. PostgreSQL can translate it. |

`encode` writes the four fields in the order `S`, `V`, `C`, `M`. The **wire encoding** does not check the form of a text. For example, it does not check that a SQLSTATE code has 5 characters.

`decode` accepts the fields in any order. In tuskpy, the four fields are necessary: `decode` rejects an `ErrorResponse` that has no `S`, `V`, `C`, or `M` field.

`decode` skips each field with an unknown field type. The [PostgreSQL docs](https://www.postgresql.org/docs/current/protocol-error-fields.html) require this, because PostgreSQL can add new field types. For example, PostgreSQL also sends the field `R` (the name of the C function that found the error). tuskpy does not have `R`, so `decode` skips it.

The second part of the doctest shows this. It takes the four fields of the example (positions 5 to 43). It adds the unknown field `R` with the text `int4div`, then the zero byte that ends the list. `decode` gives the same `ErrorResponse` as for the example.

```pycon
>>> from tuskpy.protocol import ErrorResponse, TuskpyEncoding
>>> encoding = TuskpyEncoding()
>>> data = encoding.encode(ErrorResponse("ERROR", "ERROR", "22012", "division by zero"))
>>> data.hex(" ")
'45 00 00 00 2c 53 45 52 52 4f 52 00 56 45 52 52 4f 52 00 43 32 32 30 31 32 00 4d 64 69 76 69 73 69 6f 6e 20 62 79 20 7a 65 72 6f 00 00'
>>> encoding.decode(data)
ErrorResponse(localized_severity='ERROR', severity='ERROR', code='22012', message='division by zero')
>>> known_fields = data[5:44]
>>> unknown_field = b"R" + b"int4div\x00"
>>> payload = known_fields + unknown_field + b"\x00"
>>> data = b"E" + (4 + len(payload)).to_bytes(4, "big") + payload
>>> encoding.decode(data)
ErrorResponse(localized_severity='ERROR', severity='ERROR', code='22012', message='division by zero')

```

### Terminate

The **frontend** sends `Terminate` to close the connection. Type byte `X`.

Example: `Terminate()`, 5 bytes.

| Position | Size | Bytes (hex) | Content |
|---|---|---|---|
| 0 | 1 | `58` | Type byte `X`. |
| 1 | 4 | `00 00 00 04` | Length 4 = 4 (length) + 0 (payload). |

```pycon
>>> from tuskpy.protocol import Terminate, TuskpyEncoding
>>> encoding = TuskpyEncoding()
>>> data = encoding.encode(Terminate())
>>> data.hex(" ")
'58 00 00 00 04'
>>> encoding.decode(data)
Terminate()

```

## The stream decoder

The **stream decoder** (`StreamDecoder`) takes the bytes of one connection in chunks of any size and gives complete **protocol messages**, in wire order. It reads the frontend to backend direction: first one `StartupMessage`, then typed messages.

The stream decoder never reads a socket. The caller reads the socket and gives the bytes to the stream decoder. So a test can choose each split of the bytes, and the same stream decoder works with each kind of socket.

### Usage rules

1. Give each chunk to `feed()` when it comes.
2. After each `feed()`, read `get_messages()` until it yields no more messages.
3. When the socket gives `b""`, the **frontend** has closed the connection. Call `end_of_stream()` once. Do not use `feed(b"")` to tell the end: it means "no new bytes", not "no more bytes".
4. After `end_of_stream()`, do not call `feed()` or `end_of_stream()`. Both calls raise a `RuntimeError`, also when `end_of_stream()` raised a `WireEncodingError`. `get_messages()` still yields the complete messages in the buffer.
5. If `end_of_stream()` raises a `WireEncodingError`, the **backend** logs the error. It does not send an `ErrorResponse`, because the **frontend** is gone.
6. When the **backend** gets a `Terminate`, it stops the loop. It reads no more bytes, so it does not call `end_of_stream()`.

### The end of the stream

`get_messages()` cannot tell "more bytes come later" from "the connection is closed". In both cases, the buffer can hold part of a message, and `get_messages()` yields nothing. Only the caller sees the close, so the caller must tell the stream decoder with `end_of_stream()`.

PostgreSQL has no such call. In [`pqcomm.c`](https://github.com/postgres/postgres/blob/master/src/backend/libpq/pqcomm.c), the function that decodes a message also reads the socket, so it sees the close itself. The stream decoder reads no socket, so `end_of_stream()` gives it the same information. The result is the same as in PostgreSQL:

| The stream ends ... | PostgreSQL | `end_of_stream()` |
|---|---|---|
| before the first byte | No error | No error |
| after a complete message | No error | No error |
| inside a `StartupMessage` | `incomplete startup packet` | `stream ends inside a message: <n> bytes left` |
| inside the header of a typed message | `unexpected EOF within message length word` | `stream ends inside a message: <n> bytes left` |
| inside the body of a typed message | `incomplete message from client` | `stream ends inside a message: <n> bytes left` |

`<n>` is the number of bytes after the last complete message. `end_of_stream()` gives a number of bytes, not the bytes, because a part of a `StartupMessage` can have up to 10004 bytes.

`end_of_stream()` does not decode messages. Complete messages that the caller did not read stay in the buffer, and they are not an error. PostgreSQL also reads all complete messages before it sees the close.

The doctest gives the bytes of a `StartupMessage` and a `Query` in three chunks. The first chunk has 3 bytes, so it holds no complete message. The second chunk completes the `StartupMessage` and starts the `Query`. The third chunk completes the `Query`.

```pycon
>>> from tuskpy.protocol import Query, StartupMessage, StreamDecoder, TuskpyEncoding
>>> encoding = TuskpyEncoding()
>>> data = encoding.encode_startup(
...     StartupMessage(196608, (("user", "alice"),))
... ) + encoding.encode(Query("SELECT 1"))
>>> decoder = StreamDecoder()
>>> for chunk in (data[:3], data[3:25], data[25:]):
...     decoder.feed(chunk)
...     for message in decoder.get_messages():
...         print(message)
StartupMessage(protocol_version=196608, parameters=(('user', 'alice'),))
Query(query_string='SELECT 1')
>>> decoder.end_of_stream()

```

If the connection closes before the last byte of the `Query`, `end_of_stream()` raises. The `Query` has 14 bytes, so 13 bytes are left:

```pycon
>>> decoder = StreamDecoder()
>>> decoder.feed(data[:-1])
>>> for message in decoder.get_messages():
...     print(message)
StartupMessage(protocol_version=196608, parameters=(('user', 'alice'),))
>>> decoder.end_of_stream()
Traceback (most recent call last):
    ...
tuskpy.protocol.errors.WireEncodingError: stream ends inside a message: 13 bytes left

```
