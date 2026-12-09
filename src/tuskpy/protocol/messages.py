"""The protocol messages.

Each protocol message is one frozen dataclass. A message has the fields of
the PostgreSQL v3 message, and nothing more. The wire encoding owns the type
bytes, the lengths, the terminators, and the layout, so no message has them.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Terminate:
    """The frontend closes the connection.

    The frontend sends it as its last message. The backend then ends.

    .. versionadded:: 0.1.0
    """


@dataclass(frozen=True)
class AuthenticationOk:
    """The backend accepts the frontend.

    The backend sends it after the StartupMessage. tuskpy has no password
    authentication, so the backend sends it at once.

    .. versionadded:: 0.1.0
    """


@dataclass(frozen=True)
class ReadyForQuery:
    """The backend is ready for the next query.

    The backend sends it once after AuthenticationOk, and again at the end of
    each query cycle.

    .. versionadded:: 0.1.0
    """

    transaction_status: str
    """The transaction status of the backend, one ASCII character.

    'I' means idle (not in a transaction block). 'T' means in a transaction
    block. 'E' means in a failed transaction block. The backend rejects each
    query until the block ends.
    """


@dataclass(frozen=True)
class Query:
    """The frontend sends one SQL query to the backend.

    The backend replies with RowDescription and DataRow messages (for a
    SELECT), then CommandComplete or ErrorResponse, then ReadyForQuery.

    .. versionadded:: 0.1.0
    """

    query_string: str
    """The SQL text. It cannot contain a zero byte."""


@dataclass(frozen=True)
class CommandComplete:
    """One SQL statement completes with no error.

    The backend sends it at the end of each SQL statement. For a SELECT, it
    comes after the last DataRow.

    .. versionadded:: 0.1.0
    """

    command_tag: str
    """The SQL command and, for most commands, the number of rows.

    For example, 'SELECT 1' (one row returned) or 'INSERT 0 1' (one row
    inserted). The wire encoding does not check the form of the tag.
    """


@dataclass(frozen=True)
class FieldDescription:
    """The description of one column in a RowDescription.

    .. versionadded:: 0.1.0
    """

    name: str
    """The column name."""

    table_oid: int
    """The OID of the table of the column, or 0 if it is not from a table."""

    column_attribute_number: int
    """The number of the column in its table, or 0 if it is not from a table."""

    type_oid: int
    """The OID of the data type of the column, for example 23 for int4."""

    type_size: int
    """The size of the data type in bytes.

    A negative value means that the size changes from value to value.
    """

    type_modifier: int
    """Data for the type, for example n in varchar(n). -1 means no modifier."""

    format_code: int
    """The format of the column values in each DataRow. 0 is text, 1 is binary.

    The wire encoding does not check the value. It checks only the Int16 range.
    """


@dataclass(frozen=True)
class RowDescription:
    """The backend describes the columns of a SELECT result.

    The backend sends it once for each SELECT result, before the DataRow
    messages.

    .. versionadded:: 0.1.0
    """

    fields: tuple[FieldDescription, ...]
    """One field description for each column, in column order."""


@dataclass(frozen=True)
class DataRow:
    """The backend sends one row of a SELECT result.

    The backend sends one DataRow for each row, after the RowDescription and
    before the CommandComplete.

    .. versionadded:: 0.1.0
    """

    values: tuple[bytes | None, ...]
    """One value for each column, in column order.

    Each value is the bytes of one column value, or None for NULL. The wire
    encoding does not decode a value. The format code in the RowDescription
    gives the format of each column.
    """


@dataclass(frozen=True)
class ErrorResponse:
    """The backend cannot complete a request, for example because of a SQL error.

    In a query cycle, ErrorResponse comes in place of CommandComplete, and
    ReadyForQuery follows it.

    .. versionadded:: 0.1.0
    """

    localized_severity: str
    """The severity, for example ERROR or FATAL. PostgreSQL can translate it."""

    severity: str
    """The severity, for example ERROR or FATAL. It is never translated."""

    code: str
    """The SQLSTATE code. Use it, not the message, to identify the error."""

    message: str
    """The error message, in one short line. PostgreSQL can translate it."""


@dataclass(frozen=True)
class StartupMessage:
    """The frontend starts a connection.

    The frontend sends it as the first message, in the startup phase. It has no
    type byte, so encode_startup and decode_startup handle it (ADR 0005).

    .. versionadded:: 0.1.0
    """

    protocol_version: int
    """The protocol version, the major version times 65536 plus the minor version.

    For example, 196608 is version 3.0. Only decode_startup checks the major
    version. The backend checks the minor version.
    """

    parameters: tuple[tuple[str, str], ...]
    """The pairs of parameter name and value, for example ('user', 'alice').

    The wire encoding checks only the structure. The backend checks the
    meaning, for example a missing user or a repeated name.
    """
