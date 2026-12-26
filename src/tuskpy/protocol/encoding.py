"""The tuskpy encoding: turns protocol messages into PostgreSQL v3 bytes and back.

The PostgreSQL type of a field selects the codec, not the meaning of the field:

- A Byte1 field (a type byte, a field type, a transaction status) uses ASCII.
- A String field uses UTF-8 and ends with a terminator.
"""

import struct
from enum import Enum, IntEnum
from typing import Literal, assert_never, overload

from tuskpy.protocol.errors import WireEncodingError
from tuskpy.protocol.messages import (
    AuthenticationOk,
    CommandComplete,
    DataRow,
    ErrorResponse,
    FieldDescription,
    Query,
    ReadyForQuery,
    RowDescription,
    StartupMessage,
    Terminate,
)

TYPE_BYTE_SIZE = 1
"""The size of the type byte at the start of a message."""

LENGTH_FIELD_SIZE = 4
"""The size of the length field. The length field counts itself."""

HEADER_SIZE = TYPE_BYTE_SIZE + LENGTH_FIELD_SIZE
"""The size of the header (the type byte, then the length field)."""

FIELD_COUNT_SIZE = 2
"""The size of the field count in a RowDescription message."""

FIELD_DESCRIPTION_FIXED_PART = struct.Struct("!ihihih")
"""The parts of a field description after the name, in wire order.

Table OID (Int32), column attribute number (Int16), type OID (Int32),
type size (Int16), type modifier (Int32), format code (Int16).
"""

COLUMN_COUNT_SIZE = 2
"""The size of the column count in a DataRow message."""

VALUE_LENGTH_SIZE = 4
"""The size of the value length before each column value."""

NULL_VALUE_SIZE = -1
"""The value size that means NULL."""

STRING_TERMINATOR = b"\x00"
"""The byte that ends each text field in the tuskpy encoding."""

FIELD_TYPE_SIZE = 1
"""The size of the field type byte before each field in an ErrorResponse."""

PROTOCOL_VERSION_SIZE = 4
"""The size of the protocol version in a StartupMessage."""

MAJOR_VERSION_SUPPORTED = 3
"""The protocol major version supported."""

MAX_INT32 = 2**31 - 1
"""The maximum Int32 value allowed."""

MIN_INT32 = -(2**31)
"""The minimum Int32 value allowed."""

MAX_INT16 = 2**15 - 1
"""The maximum Int16 value allowed."""

MIN_INT16 = -(2**15)
"""The minimum Int16 value allowed."""

MIN_STARTUP_MESSAGE_LENGTH = LENGTH_FIELD_SIZE + PROTOCOL_VERSION_SIZE
"""The minimum length of a StartupMessage, the length field and the version."""

MAX_STARTUP_MESSAGE_LENGTH = LENGTH_FIELD_SIZE + 10000
"""The maximum length of a StartupMessage, the length field and 10000 bytes.

10000 is MAX_STARTUP_PACKET_LENGTH in PostgreSQL. PostgreSQL compares it with
the length without the length field, so the same messages pass here.
"""


class WireType(Enum):
    """An integer type of the wire encoding, with its name and its limits."""

    INT16 = ("Int16", MIN_INT16, MAX_INT16)
    INT32 = ("Int32", MIN_INT32, MAX_INT32)

    def __init__(self, type_name: str, min_value: int, max_value: int) -> None:
        """Store the type name and the limits of one member."""
        self.type_name = type_name
        self.min = min_value
        self.max = max_value


Message = (
    Terminate
    | AuthenticationOk
    | ReadyForQuery
    | RowDescription
    | Query
    | CommandComplete
    | DataRow
    | ErrorResponse
)
"""A protocol message."""


class MessageType(IntEnum):
    """The type byte of each protocol message in the tuskpy encoding."""

    TERMINATE = ord("X")
    AUTHENTICATION_OK = ord("R")
    READY_FOR_QUERY = ord("Z")
    QUERY = ord("Q")
    COMMAND_COMPLETE = ord("C")
    ROW_DESCRIPTION = ord("T")
    DATA_ROW = ord("D")
    ERROR_RESPONSE = ord("E")

    @property
    def type_name(self) -> str:
        """The name of the protocol message class for this message type."""
        if self.name == "AUTHENTICATION_OK":
            return AuthenticationOk.__name__

        if self.name == "COMMAND_COMPLETE":
            return CommandComplete.__name__

        if self.name == "DATA_ROW":
            return DataRow.__name__

        if self.name == "ERROR_RESPONSE":
            return ErrorResponse.__name__

        if self.name == "QUERY":
            return Query.__name__

        if self.name == "READY_FOR_QUERY":
            return ReadyForQuery.__name__

        if self.name == "ROW_DESCRIPTION":
            return RowDescription.__name__

        if self.name == "TERMINATE":
            return Terminate.__name__

        assert_never(self.name)


class ErrorFieldType(IntEnum):
    """The field type byte of each ErrorResponse field in the tuskpy encoding."""

    LOCALIZED_SEVERITY = ord("S")
    SEVERITY = ord("V")
    CODE = ord("C")
    MESSAGE = ord("M")

    @property
    def field(self) -> str:
        """The field name in words, for the error text."""
        return self.name.lower().replace("_", " ")


def raise_if_invalid_length(
    subject: str, length: int, *, minimum: int, maximum: int | None = None
) -> None:
    """Raise an error if the value of a length field is outside its limits.

    Args:
        subject (str): The start of the error text, for example
            ``"Query message"`` or ``"StartupMessage"``.
        length (int): The value of the length field.
        minimum (int): The minimum value of the length field.
        maximum (int | None): The maximum value of the length field. None
            means no maximum. Defaults to None.

    Raises:
        WireEncodingError: If ``length`` is below ``minimum``, or if
            ``maximum`` is not None and ``length`` is above ``maximum``.
    """
    if length < minimum:
        raise WireEncodingError(f"{subject} length is below {minimum}: {length}")

    if maximum is not None and length > maximum:
        raise WireEncodingError(f"{subject} length is above {maximum}: {length}")


def _incomplete_error(subject: str, bytes_missing: int) -> WireEncodingError:
    """Make the error for bytes that end before the end of ``subject``."""
    return WireEncodingError(f"{subject} is incomplete: {bytes_missing} bytes missing")


def unpack_header_from(data: bytes, offset: int = 0) -> tuple[MessageType, int]:
    """Read and check the header of one typed message.

    The header is the type byte, then the length field. The function checks
    the type byte before the length field.

    Args:
        data (bytes): The bytes that contain the header.
        offset (int): The position of the type byte in ``data``. The default
            is 0.

    Raises:
        WireEncodingError: If the type byte is unknown, if the header is
            incomplete, or if the length field is below 4.

    Returns:
        tuple[MessageType, int]: The message type and the value of the length
        field.
    """
    if offset >= len(data):
        raise _incomplete_error("message header", HEADER_SIZE)

    (type_as_int,) = struct.unpack_from("!B", data, offset)
    if type_as_int not in MessageType:
        raise WireEncodingError(f"unknown message type: {chr(type_as_int)!r}")

    message_type = MessageType(type_as_int)
    length_field_start = offset + TYPE_BYTE_SIZE
    bytes_missing = LENGTH_FIELD_SIZE - (len(data) - length_field_start)
    if bytes_missing > 0:
        raise _incomplete_error(
            f"{message_type.type_name} message header", bytes_missing
        )

    (length,) = struct.unpack_from("!i", data, length_field_start)
    raise_if_invalid_length(
        f"{message_type.type_name} message", length, minimum=LENGTH_FIELD_SIZE
    )
    return message_type, int(length)


@overload
def _unpack_field_from(
    format: Literal["!h", "!i"], field: str, data: bytes, message_end: int
) -> int: ...


@overload
def _unpack_field_from(
    format: Literal["!s"], field: str, data: bytes, message_end: int
) -> bytes: ...


def _unpack_field_from(
    format: Literal["!h", "!i", "!s"], field: str, data: bytes, message_end: int
) -> int | bytes:
    """Check and read the field after the header of a typed message.

    Args:
        format (str): The struct format of the field. It gives the field
            size.
        field (str): The field name in words, for the error text.
        data (bytes): The bytes of the message, from the type byte on.
        message_end (int): The position of the first byte after the message.

    Raises:
        WireEncodingError: If the field runs past the message end.

    Returns:
        int | bytes: The field value, int for "!h" and "!i", bytes for "!s".
    """
    field_end = HEADER_SIZE + struct.calcsize(format)
    if field_end > message_end:
        raise WireEncodingError(
            f"{field} runs past the message end: {data[HEADER_SIZE:message_end]!r}"
        )

    (value,) = struct.unpack_from(format, data, HEADER_SIZE)
    if isinstance(value, bytes):
        return value
    return int(value)


@overload
def _unpack_only_field_from(
    format: Literal["!i"], field: str, data: bytes, message_end: int
) -> int: ...


@overload
def _unpack_only_field_from(
    format: Literal["!s"], field: str, data: bytes, message_end: int
) -> bytes: ...


def _unpack_only_field_from(
    format: Literal["!i", "!s"], field: str, data: bytes, message_end: int
) -> int | bytes:
    """Check and read the only field of the message body.

    Args:
        format (str): The struct format of the field. It gives the field
            size.
        field (str): The field name in words, for the error text.
        data (bytes): The bytes of the message, from the type byte on.
        message_end (int): The position of the first byte after the message.

    Raises:
        WireEncodingError: If the field runs past the message end, or ends
            before it.

    Returns:
        int | bytes: The field value, int for "!i", bytes for "!s".
    """
    value = _unpack_field_from(format, field, data, message_end)
    field_end = HEADER_SIZE + struct.calcsize(format)
    if field_end != message_end:
        body_bytes = data[HEADER_SIZE:message_end]
        raise WireEncodingError(f"{field} ends before the message end: {body_bytes!r}")
    return value


def _encode_text(field: str, text: str) -> bytes:
    """Turn text into UTF-8 bytes with a terminator."""
    if STRING_TERMINATOR.decode("utf-8") in text:
        raise WireEncodingError(f"{field} contains a zero byte: {text!r}")

    try:
        text_bytes = text.encode("utf-8")
    except UnicodeEncodeError as err:
        raise WireEncodingError(f"{field} must be UTF-8: {text!r}") from err

    return text_bytes + STRING_TERMINATOR


def _decode_string_payload(field: str, length: int, data: bytes) -> str:
    """Turn a payload that is one String into text."""
    payload_size = length - LENGTH_FIELD_SIZE
    (field_bytes,) = struct.unpack_from(f"!{payload_size}s", data, HEADER_SIZE)

    if not field_bytes.endswith(STRING_TERMINATOR):
        raise WireEncodingError(f"{field} has no terminator: {field_bytes!r}")

    text_bytes = field_bytes.removesuffix(STRING_TERMINATOR)

    if STRING_TERMINATOR in text_bytes:
        raise WireEncodingError(f"{field} contains a zero byte: {field_bytes!r}")

    return _decode_text(field, text_bytes)


def _find_terminator(
    field: str, data: bytes, start: int, message_end: int, error_start: int
) -> int:
    """Find the next terminator in data[start:message_end] and return its position."""
    try:
        terminator_position = data.index(STRING_TERMINATOR, start, message_end)
    except ValueError as err:
        raise WireEncodingError(
            f"{field} has no terminator: {data[error_start:message_end]!r}"
        ) from err

    return terminator_position


def _raise_if_out_of_range(field: str, value: int, wire_type: WireType) -> None:
    """Raise a WireEncodingError if the value is outside the WireType range."""
    if not wire_type.min <= value <= wire_type.max:
        raise WireEncodingError(f"{field} must be an {wire_type.type_name}: {value!r}")


def _decode_text(field: str, text_bytes: bytes) -> str:
    """Turn the UTF-8 bytes of a text field into text."""
    try:
        return text_bytes.decode("utf-8")
    except UnicodeDecodeError as err:
        raise WireEncodingError(f"{field} must be UTF-8: {text_bytes!r}") from err


def _decode_field(
    data: bytes, offset: int, message_end: int
) -> tuple[FieldDescription, int]:
    """Turn the bytes of one field description at offset into a FieldDescription.

    Return the field description and the offset of the next byte after it.
    """
    name_end = _find_terminator("field name", data, offset, message_end, offset)
    name = _decode_text("field name", data[offset:name_end])

    fixed_part_offset = name_end + len(STRING_TERMINATOR)
    field_end = fixed_part_offset + FIELD_DESCRIPTION_FIXED_PART.size
    if field_end > message_end:
        raise WireEncodingError(
            f"field description runs past the message end: {data[offset:message_end]!r}"
        )

    (
        table_oid,
        column_attribute_number,
        type_oid,
        type_size,
        type_modifier,
        format_code,
    ) = FIELD_DESCRIPTION_FIXED_PART.unpack_from(data, fixed_part_offset)

    field = FieldDescription(
        name=name,
        table_oid=table_oid,
        column_attribute_number=column_attribute_number,
        type_oid=type_oid,
        type_size=type_size,
        type_modifier=type_modifier,
        format_code=format_code,
    )
    return field, field_end


def _decode_value(
    data: bytes, offset: int, message_end: int
) -> tuple[bytes | None, int]:
    """Extract the bytes of one column value at offset.

    Return the extracted column value (None for NULL) and the offset of the
    next byte after it.

    The caller makes sure that the value size is inside the message.
    """
    (value_size,) = struct.unpack_from("!i", data, offset)
    start = offset + VALUE_LENGTH_SIZE
    if value_size == NULL_VALUE_SIZE:
        return None, start

    if value_size < NULL_VALUE_SIZE:
        raise WireEncodingError(f"value size is below -1: {value_size}")

    value_end = start + value_size
    if value_end > message_end:
        raise WireEncodingError(
            f"value runs past the message end: {data[offset:message_end]!r}"
        )

    return data[start:value_end], value_end


def _encode_field(field: FieldDescription) -> bytes:
    """Turn a field description into bytes."""
    name_bytes = _encode_text("field name", field.name)

    _raise_if_out_of_range("table oid", field.table_oid, WireType.INT32)
    _raise_if_out_of_range(
        "column attribute number", field.column_attribute_number, WireType.INT16
    )
    _raise_if_out_of_range("type oid", field.type_oid, WireType.INT32)
    _raise_if_out_of_range("type size", field.type_size, WireType.INT16)
    _raise_if_out_of_range("type modifier", field.type_modifier, WireType.INT32)
    _raise_if_out_of_range("format code", field.format_code, WireType.INT16)

    fixed_part_bytes = FIELD_DESCRIPTION_FIXED_PART.pack(
        field.table_oid,
        field.column_attribute_number,
        field.type_oid,
        field.type_size,
        field.type_modifier,
        field.format_code,
    )
    return name_bytes + fixed_part_bytes


def _encode_value(value: bytes | None) -> bytes:
    """Turn a column value into a pair (column value length, column value)."""
    if value is None:
        return struct.pack("!i", NULL_VALUE_SIZE)

    value_size = len(value)
    length_bytes = struct.pack("!i", value_size)
    return length_bytes + value


def _encode_error(message: ErrorResponse) -> bytes:
    """Turn an ErrorResponse into the bytes of its fields and the terminator."""
    fields = (
        (ErrorFieldType.LOCALIZED_SEVERITY, message.localized_severity),
        (ErrorFieldType.SEVERITY, message.severity),
        (ErrorFieldType.CODE, message.code),
        (ErrorFieldType.MESSAGE, message.message),
    )
    payload = b"".join(
        bytes([field_type]) + _encode_text(field_type.field, text)
        for field_type, text in fields
    )
    return payload + STRING_TERMINATOR


def _decode_error(data: bytes, message_end: int) -> ErrorResponse:
    """Turn the bytes of an ErrorResponse into an ErrorResponse.

    Unknown field types are skipped, as the PostgreSQL documentation requires.
    """
    offset = HEADER_SIZE
    texts: dict[ErrorFieldType, str] = {}

    while offset < message_end and data[offset] != STRING_TERMINATOR[0]:
        field_type_byte = data[offset]
        text_start = offset + FIELD_TYPE_SIZE
        text_end = _find_terminator("field text", data, text_start, message_end, offset)
        offset = text_end + len(STRING_TERMINATOR)
        if field_type_byte not in ErrorFieldType:
            # unknown field, skip it
            continue

        field_type = ErrorFieldType(field_type_byte)
        texts[field_type] = _decode_text(field_type.field, data[text_start:text_end])

    if offset >= message_end:
        raise WireEncodingError(
            f"field list has no terminator: {data[HEADER_SIZE:message_end]!r}"
        )

    list_end = offset + len(STRING_TERMINATOR)
    if list_end != message_end:
        raise WireEncodingError(
            f"field list ends before the message end: {data[list_end:message_end]!r}"
        )

    missing = [field for field in ErrorFieldType if field not in texts]
    if missing:
        raise WireEncodingError(
            f"{missing[0].field} is missing: {data[HEADER_SIZE:message_end]!r}"
        )

    return ErrorResponse(
        localized_severity=texts[ErrorFieldType.LOCALIZED_SEVERITY],
        severity=texts[ErrorFieldType.SEVERITY],
        code=texts[ErrorFieldType.CODE],
        message=texts[ErrorFieldType.MESSAGE],
    )


def _encode_startup_pair(name: str, value: str) -> bytes:
    """Turn one parameter name and value of a StartupMessage into bytes.

    An empty name is not possible: its zero byte would end the parameter list.
    """
    if name == "":
        raise WireEncodingError(f"parameter name is empty: {name!r}")

    return _encode_text("parameter name", name) + _encode_text("parameter value", value)


def _decode_startup_pair(
    data: bytes, offset: int, message_end: int
) -> tuple[str, str, int]:
    """Turn the byte encoded parameter pair in a StartupMessage into its components.

    This function returns the parameter's name, value, and the offset
    for the next read.
    """
    name_end = _find_terminator("parameter name", data, offset, message_end, offset)
    name = _decode_text("parameter name", data[offset:name_end])
    value_start = name_end + len(STRING_TERMINATOR)
    value_end = _find_terminator(
        "parameter value", data, value_start, message_end, value_start
    )
    value = _decode_text("parameter value", data[value_start:value_end])
    offset = value_end + len(STRING_TERMINATOR)
    return name, value, offset


class TuskpyEncoding:
    """The tuskpy encoding: turns a protocol message into bytes and back.

    The bytes are the PostgreSQL v3 bytes, for the subset of protocol messages
    that tuskpy has (ADR 0006). The wire encoding checks the structure of the
    bytes, not the meaning. The byte format page, :doc:`/architecture/protocol`,
    shows the bytes of each message.

    The StartupMessage has no type byte, so encode_startup and decode_startup
    handle it. encode and decode handle all other messages (ADR 0005).

    .. versionadded:: 0.1.0
    """

    def encode(self, message: Message) -> bytes:
        """Turn a typed protocol message into bytes.

        Args:
            message (Message): The protocol message. It cannot be a StartupMessage.

        Returns:
            The bytes of the message. They start with the type byte and the
            length.

        Raises:
            WireEncodingError: If the wire encoding cannot write the message.
                For example, a text contains a zero byte or is not UTF-8, a
                transaction status is not exactly 1 ASCII byte, or a count or
                a field description integer is out of its Int16 or Int32 range.
        """
        match message:
            case AuthenticationOk():
                message_type = MessageType.AUTHENTICATION_OK
                payload = struct.pack("!i", 0)

            case CommandComplete():
                message_type = MessageType.COMMAND_COMPLETE
                payload = _encode_text("command tag", message.command_tag)

            case DataRow():
                message_type = MessageType.DATA_ROW
                column_count = len(message.values)
                _raise_if_out_of_range("column count", column_count, WireType.INT16)
                payload = struct.pack("!h", column_count)
                payload += b"".join(_encode_value(value) for value in message.values)

            case Query():
                message_type = MessageType.QUERY
                payload = _encode_text("query string", message.query_string)

            case ReadyForQuery():
                message_type = MessageType.READY_FOR_QUERY
                error = (
                    f"transaction status must be 1 byte: {message.transaction_status!r}"
                )
                try:
                    payload = message.transaction_status.encode("ascii")
                except UnicodeEncodeError as err:
                    raise WireEncodingError(error) from err

                if len(payload) != 1:
                    raise WireEncodingError(error)

            case Terminate():
                message_type = MessageType.TERMINATE
                payload = b""

            case RowDescription():
                message_type = MessageType.ROW_DESCRIPTION
                field_count = len(message.fields)
                _raise_if_out_of_range("field count", field_count, WireType.INT16)
                payload = struct.pack("!h", field_count)
                payload += b"".join(_encode_field(field) for field in message.fields)

            case ErrorResponse():
                message_type = MessageType.ERROR_RESPONSE
                payload = _encode_error(message)

            case _ as unreachable:
                assert_never(unreachable)

        length = LENGTH_FIELD_SIZE + len(payload)
        header = struct.pack("!Bi", message_type, length)
        return header + payload

    def decode(self, data: bytes) -> Message:
        """Turn the bytes of one typed protocol message into a protocol message.

        Args:
            data (bytes): The bytes of one complete message, from the type byte on.
                decode reads only the first 1 + length bytes and ignores
                the rest.

        Returns:
            The protocol message. The type byte selects its class.

        Raises:
            WireEncodingError: If the bytes do not have the structure of a
                message. For example, the type byte is unknown, the length
                field is below 4, a text has no terminator or is not UTF-8, a
                count does not agree with the data, or an ErrorResponse has no
                S, V, C, or M field. decode checks the type byte before the
                length field.

                The bytes are incomplete if they end before the header ends
                (5 bytes) or before the message ends (1 + length bytes).
                decode checks the type byte, then the header, then the
                message.
        """
        message_type, length = unpack_header_from(data)
        message_end = TYPE_BYTE_SIZE + length
        bytes_missing = message_end - len(data)
        if bytes_missing > 0:
            raise _incomplete_error(f"{message_type.type_name} message", bytes_missing)

        if message_type is MessageType.AUTHENTICATION_OK:
            code = _unpack_only_field_from(
                "!i", "authentication code", data, message_end
            )

            if code != 0:
                raise WireEncodingError(f"unknown authentication code: {code}")

            return AuthenticationOk()

        if message_type is MessageType.TERMINATE:
            return Terminate()

        if message_type is MessageType.READY_FOR_QUERY:
            status_bytes = _unpack_only_field_from(
                "!s", "transaction status", data, message_end
            )

            try:
                transaction_status = status_bytes.decode("ascii")
            except UnicodeDecodeError as err:
                raise WireEncodingError(
                    f"transaction status must be ASCII: {status_bytes!r}"
                ) from err

            return ReadyForQuery(transaction_status=transaction_status)

        if message_type is MessageType.QUERY:
            query_string = _decode_string_payload("query string", length, data)
            return Query(query_string=query_string)

        if message_type is MessageType.COMMAND_COMPLETE:
            command_tag = _decode_string_payload("command tag", length, data)
            return CommandComplete(command_tag=command_tag)

        if message_type is MessageType.DATA_ROW:
            column_count = _unpack_field_from("!h", "column count", data, message_end)
            if column_count < 0:
                raise WireEncodingError(f"column count is negative: {column_count}")

            offset = HEADER_SIZE + COLUMN_COUNT_SIZE
            values: list[bytes | None] = []
            for _ in range(column_count):
                if offset + VALUE_LENGTH_SIZE > message_end:
                    raise WireEncodingError(f"column count is too high: {column_count}")
                value, offset = _decode_value(data, offset, message_end)
                values.append(value)

            if offset < message_end:
                raise WireEncodingError(f"column count is too low: {column_count}")

            return DataRow(values=tuple(values))

        if message_type is MessageType.ROW_DESCRIPTION:
            field_count = _unpack_field_from("!h", "field count", data, message_end)
            if field_count < 0:
                raise WireEncodingError(f"field count is negative: {field_count}")

            offset = HEADER_SIZE + FIELD_COUNT_SIZE
            fields: list[FieldDescription] = []

            for _ in range(field_count):
                if offset >= message_end:
                    raise WireEncodingError(f"field count is too high: {field_count}")
                field, offset = _decode_field(data, offset, message_end)
                fields.append(field)

            if offset < message_end:
                raise WireEncodingError(f"field count is too low: {field_count}")

            return RowDescription(fields=tuple(fields))

        if message_type is MessageType.ERROR_RESPONSE:
            return _decode_error(data, message_end)

        assert_never(message_type)

    def decode_startup(self, data: bytes) -> StartupMessage:
        """Turn the bytes of the first message of a connection into a message.

        The first message has no type byte (ADR 0005). So the length is also
        the position of the message end.

        Args:
            data (bytes): The bytes of one complete StartupMessage, from the
                length on. decode_startup reads only the first length bytes
                and ignores the rest.

        Returns:
            The StartupMessage.

        Raises:
            WireEncodingError: If the length field is below 8 or above 10004, or if the
                major protocol version is not 3, or if the bytes do not have
                the structure of a StartupMessage. For example, a parameter
                name or value has no terminator or is not UTF-8, or the
                parameter list ends before the message end.

                The bytes are incomplete if they end before the header ends
                (4 bytes, only the length field) or before the message ends
                (length bytes). decode_startup checks the header, then the
                limits of the length field, then the message.
        """
        if len(data) < LENGTH_FIELD_SIZE:
            raise _incomplete_error(
                "StartupMessage header", LENGTH_FIELD_SIZE - len(data)
            )

        (message_end,) = struct.unpack_from("!i", data)
        raise_if_invalid_length(
            StartupMessage.__name__,
            message_end,
            minimum=MIN_STARTUP_MESSAGE_LENGTH,
            maximum=MAX_STARTUP_MESSAGE_LENGTH,
        )
        if message_end > len(data):
            raise _incomplete_error("StartupMessage", message_end - len(data))

        offset = LENGTH_FIELD_SIZE
        (protocol_version,) = struct.unpack_from("!i", data, offset)
        # the most significant 16 bits contain the major version
        major_version = protocol_version >> 16
        if major_version != MAJOR_VERSION_SUPPORTED:
            raise WireEncodingError(
                f"major protocol version is not {MAJOR_VERSION_SUPPORTED}: "
                f"{major_version}"
            )

        offset += PROTOCOL_VERSION_SIZE
        list_start = offset

        # decode the pairs of parameter name and value strings
        parameters: list[tuple[str, str]] = []
        while offset < message_end:
            if data[offset] == STRING_TERMINATOR[0]:
                break
            name, value, offset = _decode_startup_pair(data, offset, message_end)
            parameters.append((name, value))

        if offset >= message_end:
            list_bytes = data[list_start:message_end]
            raise WireEncodingError(f"parameter list has no terminator: {list_bytes!r}")

        list_end = offset + len(STRING_TERMINATOR)
        if list_end != message_end:
            extra_bytes = data[list_end:message_end]
            raise WireEncodingError(
                f"parameter list ends before the message end: {extra_bytes!r}"
            )

        return StartupMessage(
            protocol_version=protocol_version, parameters=tuple(parameters)
        )

    def encode_startup(self, message: StartupMessage) -> bytes:
        """Turn the first message of a connection into bytes.

        The first message has no type byte (ADR 0005). encode_startup does not
        check the major protocol version. Only decode_startup checks it.

        Args:
            message (StartupMessage): The StartupMessage.

        Returns:
            The bytes of the message. They start with the length.

        Raises:
            WireEncodingError: If the protocol version is out of the Int32
                range, a parameter name is empty, or a parameter name or value
                contains a zero byte or is not UTF-8.
        """
        _raise_if_out_of_range(
            "protocol version", message.protocol_version, WireType.INT32
        )
        payload = b"".join(
            _encode_startup_pair(name, value) for name, value in message.parameters
        )
        version = struct.pack("!i", message.protocol_version)
        payload += STRING_TERMINATOR
        length = LENGTH_FIELD_SIZE + PROTOCOL_VERSION_SIZE + len(payload)
        header = struct.pack("!i", length)
        return header + version + payload
