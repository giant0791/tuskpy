"""The protocol messages."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Terminate:
    """Terminate the connection with the backend."""


@dataclass(frozen=True)
class AuthenticationOk:
    """The authentication exchange is successfully completed."""


@dataclass(frozen=True)
class ReadyForQuery:
    """The frontend can now issue commands."""

    transaction_status: str
    """The current transaction status indicator of the backend.

    The possible values are 'I' if idle (not in a transaction block), 'T' if in
    a transaction block, or 'E' if in a failed transaction block (the backend
    rejects queries until the block ends).
    """


@dataclass(frozen=True)
class Query:
    """Initiate a query in the backend."""

    query_string: str
    """The query string itself."""


@dataclass(frozen=True)
class CommandComplete:
    """An SQL command completed normally."""

    command_tag: str
    """The command tag.

    This is usually a single word that identifies which SQL command was completed."""


@dataclass(frozen=True)
class FieldDescription:
    """Describe a column in a row."""

    name: str
    """The field name."""

    table_oid: int
    """If the field can be identified as a column of a specific table,
    the object ID of the table; otherwise zero.
    """

    column_attribute_number: int
    """If the field can be identified as a column of a specific table,
    the attribute number of the column; otherwise zero.
    """

    type_oid: int
    """The object ID of the field's data type."""

    type_size: int
    """The data type size. Note that negative values denote variable-width types."""

    type_modifier: int
    """The type modifier. The meaning of the modifier is type-specific."""

    format_code: int
    """The format code being used for the field. Currently will be zero (text) or
    one (binary). In a RowDescription returned from the statement variant of Describe,
    the format code is not yet known and will always be zero."""


@dataclass(frozen=True)
class RowDescription:
    """Indicate that rows are about to be returned in response to a query.

    The contents of this message describe the column layout of the rows.
    This will be followed by a DataRow message for each row being returned
    to the frontend.
    """

    fields: tuple[FieldDescription, ...]
    """Meta data describing the structure of the rows being returned."""


@dataclass(frozen=True)
class DataRow:
    """One of the set of rows returned by a SELECT, FETCH, etc. query."""

    values: tuple[bytes | None, ...]
    """The value of the column, in the format indicated by the associated
    format code.

    Each value is the bytes of one column value, or None for NULL.
    The message does not decode the values, because the format code is
    in RowDescription.
    """


@dataclass(frozen=True)
class ErrorResponse:
    """An error occurred in the backend."""

    localized_severity: str
    """The severity.

    The field contents are ERROR, FATAL, or PANIC (in an error message),
    or a localized translation of one of these.
    """

    severity: str
    """The severity, never localized.

    The field contents are ERROR, FATAL, or PANIC (in an error message).
    This is identical to localized_severity except that the contents are
    never localized.
    """

    code: str
    """The SQLSTATE code for the error. Not localizable."""

    message: str
    """The primary human-readable error message.

    This should be accurate but terse (typically one line).
    The text can be localized. Use code, not message, to identify the error.
    """


@dataclass(frozen=True)
class StartupMessage:
    """The message the frontend sends to begin a session."""

    protocol_version: int
    """The protocol major and minor version numbers."""

    parameters: tuple[tuple[str, str], ...]
    """The pairs of parameter name and value strings.

    The names are user, database, options, replication, or the name of
    any run-time parameter.

    .. Important::
        The backend is responsible to check completeness and meaning of
        parameters.
    """
