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
