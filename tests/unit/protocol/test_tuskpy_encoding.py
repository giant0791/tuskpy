import re
from dataclasses import replace

import pytest

from tuskpy.protocol import (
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
    TuskpyEncoding,
    WireEncodingError,
)


def test_terminate_survives_a_round_trip_through_the_tuskpy_encoding():
    encoding = TuskpyEncoding()
    message = Terminate()

    data = encoding.encode(message)
    decoded = encoding.decode(data)

    assert isinstance(data, bytes)
    assert decoded == message


def test_authentication_ok_has_the_postgresql_bytes_and_survives_a_round_trip():
    encoding = TuskpyEncoding()
    message = AuthenticationOk()

    data = encoding.encode(message)
    decoded = encoding.decode(data)

    assert data == bytes.fromhex("52 00000008 00000000")
    assert decoded == message


@pytest.mark.parametrize(
    ("data", "error_text"),
    [
        (bytes.fromhex("52 00000008 00000003"), "unknown authentication code: 3"),
        (bytes.fromhex("52 00000008 00000005"), "unknown authentication code: 5"),
        (bytes.fromhex("52 00000008 ffffffff"), "unknown authentication code: -1"),
    ],
    ids=["cleartext-password", "md5-password", "negative"],
)
def test_authentication_with_an_unknown_code_does_not_decode(data, error_text):
    encoding = TuskpyEncoding()

    with pytest.raises(WireEncodingError, match=re.escape(error_text)):
        encoding.decode(data)


@pytest.mark.parametrize(
    ("data", "field_bytes"),
    [
        pytest.param(
            bytes.fromhex("52 00000007 000000"), b"\x00\x00\x00", id="3-body-bytes"
        ),
        pytest.param(bytes.fromhex("52 00000004"), b"", id="no-body"),
        pytest.param(
            bytes.fromhex("52 00000004 00000000"),
            b"",
            id="bytes-after-the-message-end",
        ),
    ],
)
def test_authentication_with_a_code_past_the_message_end_does_not_decode(
    data, field_bytes
):
    encoding = TuskpyEncoding()

    with pytest.raises(
        WireEncodingError,
        match=re.escape(
            f"authentication code runs past the message end: {field_bytes!r}"
        ),
    ):
        encoding.decode(data)


@pytest.mark.parametrize(
    ("data", "body_bytes"),
    [
        pytest.param(
            bytes.fromhex("52 00000009 00000000 ff"),
            b"\x00\x00\x00\x00\xff",
            id="1-byte-after-the-code",
        ),
        pytest.param(
            bytes.fromhex("52 00000009 00000000 ff 5a"),
            b"\x00\x00\x00\x00\xff",
            id="bytes-after-the-message-end",
        ),
        pytest.param(
            bytes.fromhex("52 00000009 00000003 ff"),
            b"\x00\x00\x00\x03\xff",
            id="unknown-code",
        ),
    ],
)
def test_authentication_with_a_code_before_the_message_end_does_not_decode(
    data, body_bytes
):
    encoding = TuskpyEncoding()

    with pytest.raises(
        WireEncodingError,
        match=re.escape(
            f"authentication code ends before the message end: {body_bytes!r}"
        ),
    ):
        encoding.decode(data)


def test_authentication_ok_with_bytes_after_the_message_end_decodes():
    encoding = TuskpyEncoding()
    data = bytes.fromhex("52 00000008 00000000 5a")

    decoded = encoding.decode(data)

    assert decoded == AuthenticationOk()


@pytest.mark.parametrize(
    ("data", "error_text"),
    [
        (bytes.fromhex("70 00000004"), "unknown message type: 'p'"),
        (bytes.fromhex("00 00000004"), "unknown message type: '\\x00'"),
        (bytes.fromhex("70 00000003"), "unknown message type: 'p'"),
    ],
    ids=["password-message", "zero-byte", "password-message-length-below-4"],
)
def test_message_with_an_unknown_type_does_not_decode(data, error_text):
    encoding = TuskpyEncoding()

    with pytest.raises(WireEncodingError, match=re.escape(error_text)):
        encoding.decode(data)


@pytest.mark.parametrize(
    ("data", "error_text"),
    [
        (bytes.fromhex("51 00000003"), "Query message length is below 4: 3"),
        (bytes.fromhex("58 00000003"), "Terminate message length is below 4: 3"),
        (bytes.fromhex("58 ffffffff"), "Terminate message length is below 4: -1"),
        (bytes.fromhex("52 00000003"), "AuthenticationOk message length is below 4: 3"),
    ],
    ids=["query", "terminate", "terminate-negative", "authentication-ok"],
)
def test_message_with_a_length_below_4_does_not_decode(data, error_text):
    encoding = TuskpyEncoding()

    with pytest.raises(WireEncodingError, match=f"^{re.escape(error_text)}$"):
        encoding.decode(data)


@pytest.mark.parametrize(
    ("transaction_status", "expected"),
    [
        ("I", bytes.fromhex("5a 00000005 49")),
        ("T", bytes.fromhex("5a 00000005 54")),
        ("E", bytes.fromhex("5a 00000005 45")),
    ],
)
def test_ready_for_query_has_the_postgresql_bytes_and_survives_a_round_trip(
    transaction_status: str, expected: bytes
):
    encoding = TuskpyEncoding()
    message = ReadyForQuery(transaction_status=transaction_status)

    data = encoding.encode(message)
    decoded = encoding.decode(data)

    assert data == expected
    assert decoded == message


@pytest.mark.parametrize(
    "transaction_status",
    ["", "IT", "é"],
    ids=["no-byte", "two-characters", "one-character-two-utf8-bytes"],
)
def test_ready_for_query_with_a_status_that_is_not_one_byte_does_not_encode(
    transaction_status: str,
):
    encoding = TuskpyEncoding()
    message = ReadyForQuery(transaction_status=transaction_status)

    with pytest.raises(WireEncodingError, match="transaction status must be 1 byte"):
        encoding.encode(message)


@pytest.mark.parametrize(
    "status_byte",
    ["80", "e9", "ff"],
    ids=["lowest-non-ascii", "latin-1-e-acute", "highest"],
)
def test_ready_for_query_with_a_non_ascii_status_byte_does_not_decode(
    status_byte: str,
):
    encoding = TuskpyEncoding()
    data = bytes.fromhex(f"5a 00000005 {status_byte}")

    with pytest.raises(WireEncodingError, match="transaction status must be ASCII"):
        encoding.decode(data)


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(bytes.fromhex("5a 00000004"), id="no-body"),
        pytest.param(bytes.fromhex("5a 00000004 49"), id="bytes-after-the-message-end"),
    ],
)
def test_ready_for_query_with_a_status_past_the_message_end_does_not_decode(data):
    encoding = TuskpyEncoding()

    with pytest.raises(
        WireEncodingError,
        match=re.escape("transaction status runs past the message end: b''"),
    ):
        encoding.decode(data)


@pytest.mark.parametrize(
    ("data", "body_bytes"),
    [
        pytest.param(
            bytes.fromhex("5a 00000006 49 ff"),
            b"I\xff",
            id="1-byte-after-the-status",
        ),
        pytest.param(
            bytes.fromhex("5a 00000006 49 ff 5a"),
            b"I\xff",
            id="bytes-after-the-message-end",
        ),
        pytest.param(
            bytes.fromhex("5a 00000006 ff ff"),
            b"\xff\xff",
            id="non-ascii-status",
        ),
    ],
)
def test_ready_for_query_with_a_status_before_the_message_end_does_not_decode(
    data, body_bytes
):
    encoding = TuskpyEncoding()

    with pytest.raises(
        WireEncodingError,
        match=re.escape(
            f"transaction status ends before the message end: {body_bytes!r}"
        ),
    ):
        encoding.decode(data)


def test_ready_for_query_with_bytes_after_the_message_end_decodes():
    encoding = TuskpyEncoding()
    data = bytes.fromhex("5a 00000005 49 5a")

    decoded = encoding.decode(data)

    assert decoded == ReadyForQuery(transaction_status="I")


def test_query_has_the_postgresql_bytes_and_survives_a_round_trip():
    encoding = TuskpyEncoding()
    message = Query(query_string="SELECT 1")

    data = encoding.encode(message)
    decoded = encoding.decode(data)

    assert data == bytes.fromhex("51 0000000d 53454c4543542031 00")
    assert decoded == message


def test_query_without_a_string_terminator_does_not_decode():
    encoding = TuskpyEncoding()
    data = bytes.fromhex("51 00000008 61626364")

    with pytest.raises(WireEncodingError, match="query string has no terminator"):
        encoding.decode(data)


def test_query_with_a_zero_byte_but_no_terminator_as_last_byte_does_not_decode():
    encoding = TuskpyEncoding()
    data = bytes.fromhex("51 00000007 61 00 62")

    with pytest.raises(
        WireEncodingError,
        match=re.escape("query string has no terminator: b'a\\x00b'"),
    ):
        encoding.decode(data)


@pytest.mark.parametrize(
    "data",
    [
        bytes.fromhex("51 00000006 c3 00"),
        bytes.fromhex("51 00000008 61 ff 62 00"),
    ],
)
def test_query_with_invalid_utf8_does_not_decode(data):
    encoding = TuskpyEncoding()

    with pytest.raises(WireEncodingError, match="query string must be UTF-8"):
        encoding.decode(data)


@pytest.mark.parametrize(
    "data",
    [
        bytes.fromhex("51 00000008 61 00 62 00"),
        bytes.fromhex("51 00000006 00 00"),
    ],
)
def test_query_with_a_zero_byte_inside_the_text_does_not_decode(data):
    encoding = TuskpyEncoding()

    with pytest.raises(WireEncodingError, match="query string contains a zero byte"):
        encoding.decode(data)


@pytest.mark.parametrize("query_string", ["a\x00b", "\x00"])
def test_query_with_a_zero_byte_inside_the_text_does_not_encode(query_string):
    encoding = TuskpyEncoding()
    message = Query(query_string=query_string)

    with pytest.raises(WireEncodingError, match="query string contains a zero byte"):
        encoding.encode(message)


def test_query_with_a_surrogate_in_the_text_does_not_encode():
    encoding = TuskpyEncoding()
    message = Query(query_string="\ud800")

    with pytest.raises(
        WireEncodingError, match=re.escape("query string must be UTF-8: '\\ud800'")
    ):
        encoding.encode(message)


@pytest.mark.parametrize(
    ("command_tag", "expected_hex"),
    [
        ("SELECT 1", "43 0000000d 53454c4543542031 00"),
        ("INSERT 0 3", "43 0000000f 494e5345525420302033 00"),
    ],
)
def test_command_complete_has_the_postgresql_bytes_and_survives_a_round_trip(
    command_tag, expected_hex
):
    encoding = TuskpyEncoding()
    message = CommandComplete(command_tag=command_tag)

    data = encoding.encode(message)
    decoded = encoding.decode(data)

    assert data == bytes.fromhex(expected_hex)
    assert decoded == message


def test_command_complete_with_invalid_utf8_does_not_decode():
    encoding = TuskpyEncoding()
    data = bytes.fromhex("43 00000006 c3 00")

    with pytest.raises(WireEncodingError, match="command tag must be UTF-8"):
        encoding.decode(data)


@pytest.mark.parametrize(
    ("data", "error_text"),
    [
        (
            bytes.fromhex("43 00000008 61626364"),
            "command tag has no terminator: b'abcd'",
        ),
        (
            bytes.fromhex("43 00000007 61 00 62"),
            "command tag has no terminator: b'a\\x00b'",
        ),
    ],
    ids=["no-zero-byte", "zero-byte-but-not-last"],
)
def test_command_complete_without_a_string_terminator_does_not_decode(data, error_text):
    encoding = TuskpyEncoding()

    with pytest.raises(WireEncodingError, match=re.escape(error_text)):
        encoding.decode(data)


@pytest.mark.parametrize(
    ("data", "error_text"),
    [
        (
            bytes.fromhex("43 00000008 61 00 62 00"),
            "command tag contains a zero byte: b'a\\x00b\\x00'",
        ),
        (
            bytes.fromhex("43 00000006 00 00"),
            "command tag contains a zero byte: b'\\x00\\x00'",
        ),
    ],
    ids=["inside", "only-zero-byte"],
)
def test_command_complete_with_a_zero_byte_inside_the_text_does_not_decode(
    data, error_text
):
    encoding = TuskpyEncoding()

    with pytest.raises(WireEncodingError, match=re.escape(error_text)):
        encoding.decode(data)


@pytest.mark.parametrize(
    ("command_tag", "error_text"),
    [
        ("a\x00b", "command tag contains a zero byte: 'a\\x00b'"),
        ("\x00", "command tag contains a zero byte: '\\x00'"),
    ],
    ids=["inside", "only-zero-byte"],
)
def test_command_complete_with_a_zero_byte_inside_the_text_does_not_encode(
    command_tag, error_text
):
    encoding = TuskpyEncoding()
    message = CommandComplete(command_tag=command_tag)

    with pytest.raises(WireEncodingError, match=re.escape(error_text)):
        encoding.encode(message)


ID_FIELD = FieldDescription(
    name="id",
    table_oid=16384,
    column_attribute_number=1,
    type_oid=23,
    type_size=4,
    type_modifier=-1,
    format_code=0,
)
ID_FIELD_HEX = "6964 00 00004000 0001 00000017 0004 ffffffff 0000"

NAME_FIELD = FieldDescription(
    name="name",
    table_oid=16384,
    column_attribute_number=2,
    type_oid=25,
    type_size=-1,
    type_modifier=-1,
    format_code=0,
)
NAME_FIELD_HEX = "6e616d65 00 00004000 0002 00000019 ffff ffffffff 0000"


@pytest.mark.parametrize(
    ("fields", "expected_hex"),
    [
        ((), "54 00000006 0000"),
        ((ID_FIELD,), f"54 0000001b 0001 {ID_FIELD_HEX}"),
        ((ID_FIELD, NAME_FIELD), f"54 00000032 0002 {ID_FIELD_HEX} {NAME_FIELD_HEX}"),
    ],
)
def test_row_description_has_the_postgresql_bytes_and_survives_a_round_trip(
    fields, expected_hex
):
    encoding = TuskpyEncoding()
    message = RowDescription(fields=fields)

    data = encoding.encode(message)
    decoded = encoding.decode(data)

    assert data == bytes.fromhex(expected_hex)
    assert decoded == message


@pytest.mark.parametrize(
    "data",
    [
        bytes.fromhex("54 00000008 0001 6964"),
        bytes.fromhex("54 00000008 0001 6964 00"),
    ],
)
def test_row_description_with_a_field_name_without_a_terminator_does_not_decode(
    data,
):
    encoding = TuskpyEncoding()

    with pytest.raises(WireEncodingError, match="field name has no terminator"):
        encoding.decode(data)


@pytest.mark.parametrize(
    ("data", "field_count"),
    [
        (bytes.fromhex(f"54 0000001b 0002 {ID_FIELD_HEX}"), 2),
        (bytes.fromhex(f"54 00000032 0003 {ID_FIELD_HEX} {NAME_FIELD_HEX}"), 3),
        (bytes.fromhex(f"54 0000001b 0002 {ID_FIELD_HEX} {NAME_FIELD_HEX}"), 2),
    ],
)
def test_row_description_with_a_field_count_that_is_too_high_does_not_decode(
    data, field_count
):
    encoding = TuskpyEncoding()

    with pytest.raises(
        WireEncodingError, match=f"field count is too high: {field_count}"
    ):
        encoding.decode(data)


@pytest.mark.parametrize(
    ("data", "field_count"),
    [
        (bytes.fromhex(f"54 00000032 0001 {ID_FIELD_HEX} {NAME_FIELD_HEX}"), 1),
        (bytes.fromhex(f"54 0000001b 0000 {ID_FIELD_HEX}"), 0),
        (bytes.fromhex("54 00000007 0000 00"), 0),
    ],
)
def test_row_description_with_a_field_count_that_is_too_low_does_not_decode(
    data, field_count
):
    encoding = TuskpyEncoding()

    with pytest.raises(
        WireEncodingError, match=f"field count is too low: {field_count}"
    ):
        encoding.decode(data)


@pytest.mark.parametrize(
    "data",
    [
        bytes.fromhex("54 0000000b 0001 6964 00 0000"),
        bytes.fromhex(f"54 0000000b 0001 {ID_FIELD_HEX}"),
        bytes.fromhex(f"54 0000001a 0001 {ID_FIELD_HEX}"),
    ],
)
def test_row_description_with_a_field_description_past_the_message_end_does_not_decode(
    data,
):
    encoding = TuskpyEncoding()

    with pytest.raises(
        WireEncodingError, match="field description runs past the message end"
    ):
        encoding.decode(data)


@pytest.mark.parametrize(
    ("data", "field_count"),
    [
        (bytes.fromhex("54 00000006 ffff"), -1),
        (bytes.fromhex(f"54 0000001b 8000 {ID_FIELD_HEX}"), -32768),
    ],
)
def test_row_description_with_a_negative_field_count_does_not_decode(data, field_count):
    encoding = TuskpyEncoding()

    with pytest.raises(
        WireEncodingError, match=f"field count is negative: {field_count}"
    ):
        encoding.decode(data)


@pytest.mark.parametrize(
    ("data", "field_bytes"),
    [
        pytest.param(bytes.fromhex("54 00000005 01"), b"\x01", id="1-body-byte"),
        pytest.param(bytes.fromhex("54 00000004"), b"", id="no-body"),
        pytest.param(
            bytes.fromhex("54 00000004 0000"), b"", id="bytes-after-the-message-end"
        ),
    ],
)
def test_row_description_with_a_field_count_past_the_message_end_does_not_decode(
    data, field_bytes
):
    encoding = TuskpyEncoding()

    with pytest.raises(
        WireEncodingError,
        match=re.escape(f"field count runs past the message end: {field_bytes!r}"),
    ):
        encoding.decode(data)


def test_row_description_with_a_field_count_out_of_the_int16_range_does_not_encode():
    encoding = TuskpyEncoding()
    message = RowDescription(fields=(ID_FIELD,) * 2**15)

    with pytest.raises(
        WireEncodingError, match=re.escape("field count must be an Int16: 32768")
    ):
        encoding.encode(message)


@pytest.mark.parametrize(
    ("fields", "error_text"),
    [
        (
            (replace(ID_FIELD, name="i\x00d"),),
            "field name contains a zero byte: 'i\\x00d'",
        ),
        (
            (ID_FIELD, replace(NAME_FIELD, name="\x00")),
            "field name contains a zero byte: '\\x00'",
        ),
    ],
    ids=["inside", "only-zero-byte-in-the-second-field"],
)
def test_row_description_with_a_zero_byte_inside_a_field_name_does_not_encode(
    fields, error_text
):
    encoding = TuskpyEncoding()
    message = RowDescription(fields=fields)

    with pytest.raises(WireEncodingError, match=re.escape(error_text)):
        encoding.encode(message)


@pytest.mark.parametrize(
    ("table_oid", "error_text"),
    [
        (2**31, "table oid must be an Int32: 2147483648"),
        (-(2**31) - 1, "table oid must be an Int32: -2147483649"),
    ],
    ids=["above", "below"],
)
def test_row_description_with_a_table_oid_out_of_the_int32_range_does_not_encode(
    table_oid, error_text
):
    encoding = TuskpyEncoding()
    message = RowDescription(fields=(replace(ID_FIELD, table_oid=table_oid),))

    with pytest.raises(WireEncodingError, match=re.escape(error_text)):
        encoding.encode(message)


@pytest.mark.parametrize(
    ("column_attribute_number", "error_text"),
    [
        (2**15, "column attribute number must be an Int16: 32768"),
        (-(2**15) - 1, "column attribute number must be an Int16: -32769"),
    ],
    ids=["above", "below"],
)
def test_column_attribute_number_out_of_the_int16_range_does_not_encode(
    column_attribute_number, error_text
):
    encoding = TuskpyEncoding()
    message = RowDescription(
        fields=(replace(ID_FIELD, column_attribute_number=column_attribute_number),)
    )

    with pytest.raises(WireEncodingError, match=re.escape(error_text)):
        encoding.encode(message)


@pytest.mark.parametrize(
    ("type_oid", "error_text"),
    [
        (2**31, "type oid must be an Int32: 2147483648"),
        (-(2**31) - 1, "type oid must be an Int32: -2147483649"),
    ],
    ids=["above", "below"],
)
def test_type_oid_out_of_the_int32_range_does_not_encode(type_oid, error_text):
    encoding = TuskpyEncoding()
    message = RowDescription(fields=(replace(ID_FIELD, type_oid=type_oid),))

    with pytest.raises(WireEncodingError, match=re.escape(error_text)):
        encoding.encode(message)


@pytest.mark.parametrize(
    ("type_size", "error_text"),
    [
        (2**15, "type size must be an Int16: 32768"),
        (-(2**15) - 1, "type size must be an Int16: -32769"),
    ],
    ids=["above", "below"],
)
def test_type_size_out_of_the_int16_range_does_not_encode(type_size, error_text):
    encoding = TuskpyEncoding()
    message = RowDescription(fields=(replace(ID_FIELD, type_size=type_size),))

    with pytest.raises(WireEncodingError, match=re.escape(error_text)):
        encoding.encode(message)


@pytest.mark.parametrize(
    ("type_modifier", "error_text"),
    [
        (2**31, "type modifier must be an Int32: 2147483648"),
        (-(2**31) - 1, "type modifier must be an Int32: -2147483649"),
    ],
    ids=["above", "below"],
)
def test_type_modifier_out_of_the_int32_range_does_not_encode(
    type_modifier, error_text
):
    encoding = TuskpyEncoding()
    message = RowDescription(fields=(replace(ID_FIELD, type_modifier=type_modifier),))

    with pytest.raises(WireEncodingError, match=re.escape(error_text)):
        encoding.encode(message)


@pytest.mark.parametrize(
    ("format_code", "error_text"),
    [
        (2**15, "format code must be an Int16: 32768"),
        (-(2**15) - 1, "format code must be an Int16: -32769"),
    ],
    ids=["above", "below"],
)
def test_format_code_out_of_the_int16_range_does_not_encode(format_code, error_text):
    encoding = TuskpyEncoding()
    message = RowDescription(fields=(replace(ID_FIELD, format_code=format_code),))

    with pytest.raises(WireEncodingError, match=re.escape(error_text)):
        encoding.encode(message)


@pytest.mark.parametrize(
    ("values", "expected_hex"),
    [
        ((), "44 00000006 0000"),
        ((b"1",), "44 0000000b 0001 00000001 31"),
        ((b"1", b"alice"), "44 00000014 0002 00000001 31 00000005 616c696365"),
    ],
)
def test_data_row_has_the_postgresql_bytes_and_survives_a_round_trip(
    values, expected_hex
):
    encoding = TuskpyEncoding()
    message = DataRow(values=values)

    data = encoding.encode(message)
    decoded = encoding.decode(data)

    assert data == bytes.fromhex(expected_hex)
    assert decoded == message


@pytest.mark.parametrize(
    ("values", "expected_hex"),
    [
        ((None,), "44 0000000a 0001 ffffffff"),
        ((b"1", None, b""), "44 00000013 0003 00000001 31 ffffffff 00000000"),
    ],
)
def test_data_row_with_a_null_value_has_the_postgresql_bytes_and_survives_a_round_trip(
    values, expected_hex
):
    encoding = TuskpyEncoding()
    message = DataRow(values=values)

    data = encoding.encode(message)
    decoded = encoding.decode(data)

    assert data == bytes.fromhex(expected_hex)
    assert decoded == message


@pytest.mark.parametrize(
    ("data", "value_size"),
    [
        (bytes.fromhex("44 0000000f 0002 fffffffe 00000001 31"), -2),
        (bytes.fromhex("44 0000000a 0001 80000000"), -2147483648),
    ],
)
def test_data_row_with_a_value_size_below_minus_one_does_not_decode(data, value_size):
    encoding = TuskpyEncoding()

    with pytest.raises(
        WireEncodingError, match=f"value size is below -1: {value_size}"
    ):
        encoding.decode(data)


@pytest.mark.parametrize(
    "data",
    [
        bytes.fromhex("44 0000000b 0001 00000005 31"),
        bytes.fromhex("44 0000000b 0001 00000005 31 5a 00000005 49"),
        bytes.fromhex("44 00000010 0002 00000001 31 00000005 32 5a 00000005 49"),
    ],
)
def test_data_row_with_a_value_past_the_message_end_does_not_decode(data):
    encoding = TuskpyEncoding()

    with pytest.raises(WireEncodingError, match="value runs past the message end"):
        encoding.decode(data)


@pytest.mark.parametrize(
    ("data", "column_count"),
    [
        (bytes.fromhex("44 00000006 0001 ffffffff"), 1),
        (bytes.fromhex("44 0000000b 0002 00000001 31 5a 00000005 49"), 2),
        (bytes.fromhex("44 00000008 0001 0000 5a 00000005 49"), 1),
    ],
)
def test_data_row_with_a_column_count_that_is_too_high_does_not_decode(
    data, column_count
):
    encoding = TuskpyEncoding()

    with pytest.raises(
        WireEncodingError, match=f"column count is too high: {column_count}"
    ):
        encoding.decode(data)


@pytest.mark.parametrize(
    ("data", "column_count"),
    [
        (bytes.fromhex("44 0000000b 0000 00000001 31"), 0),
        (bytes.fromhex("44 00000010 0001 00000001 31 00000001 32"), 1),
        (bytes.fromhex("44 0000000f 0001 00000001 31 ffffffff 5a 00000005 49"), 1),
        (bytes.fromhex("44 00000007 0000 00"), 0),
    ],
)
def test_data_row_with_a_column_count_that_is_too_low_does_not_decode(
    data, column_count
):
    encoding = TuskpyEncoding()

    with pytest.raises(
        WireEncodingError, match=f"column count is too low: {column_count}"
    ):
        encoding.decode(data)


@pytest.mark.parametrize(
    ("data", "column_count"),
    [
        (bytes.fromhex("44 00000006 ffff"), -1),
        (bytes.fromhex("44 0000000b 8000 00000001 31"), -32768),
    ],
)
def test_data_row_with_a_negative_column_count_does_not_decode(data, column_count):
    encoding = TuskpyEncoding()

    with pytest.raises(
        WireEncodingError, match=f"column count is negative: {column_count}"
    ):
        encoding.decode(data)


@pytest.mark.parametrize(
    ("data", "field_bytes"),
    [
        pytest.param(bytes.fromhex("44 00000005 01"), b"\x01", id="1-body-byte"),
        pytest.param(bytes.fromhex("44 00000004"), b"", id="no-body"),
        pytest.param(
            bytes.fromhex("44 00000004 0000"), b"", id="bytes-after-the-message-end"
        ),
    ],
)
def test_data_row_with_a_column_count_past_the_message_end_does_not_decode(
    data, field_bytes
):
    encoding = TuskpyEncoding()

    with pytest.raises(
        WireEncodingError,
        match=re.escape(f"column count runs past the message end: {field_bytes!r}"),
    ):
        encoding.decode(data)


def test_data_row_with_a_column_count_out_of_the_int16_range_does_not_encode():
    encoding = TuskpyEncoding()
    message = DataRow(values=(None,) * 2**15)

    with pytest.raises(
        WireEncodingError, match=re.escape("column count must be an Int16: 32768")
    ):
        encoding.encode(message)


@pytest.mark.parametrize(
    ("localized_severity", "message_text", "expected_hex"),
    [
        (
            "ERROR",
            'relation "users" does not exist',
            "45 0000003b"
            " 53 4552524f5200"
            " 56 4552524f5200"
            " 43 343250303100"
            " 4d 72656c6174696f6e202275736572732220646f6573206e6f7420657869737400"
            " 00",
        ),
        (
            "FEHLER",
            "Relation »users« existiert nicht",
            "45 0000003f"
            " 53 4645484c455200"
            " 56 4552524f5200"
            " 43 343250303100"
            " 4d 52656c6174696f6e20c2bb7573657273c2ab20657869737469657274206e6963687400"
            " 00",
        ),
    ],
    ids=["english", "german-localized"],
)
def test_error_response_has_the_postgresql_bytes_and_survives_a_round_trip(
    localized_severity, message_text, expected_hex
):
    encoding = TuskpyEncoding()
    message = ErrorResponse(
        localized_severity=localized_severity,
        severity="ERROR",
        code="42P01",
        message=message_text,
    )

    data = encoding.encode(message)
    decoded = encoding.decode(data)

    assert data == bytes.fromhex(expected_hex)
    assert decoded == message


@pytest.mark.parametrize(
    "data",
    [
        bytes.fromhex(
            "45 00000028"
            " 53 4552524f5200"
            " 56 4552524f5200"
            " 5a 66757475726500"
            " 43 343250303100"
            " 4d 6f6f707300"
            " 00"
        ),
        bytes.fromhex(
            "45 00000028"
            " 5a 66757475726500"
            " 53 4552524f5200"
            " 56 4552524f5200"
            " 43 343250303100"
            " 4d 6f6f707300"
            " 00"
        ),
        bytes.fromhex(
            "45 00000028"
            " 53 4552524f5200"
            " 56 4552524f5200"
            " 43 343250303100"
            " 4d 6f6f707300"
            " 5a 66757475726500"
            " 00"
        ),
        bytes.fromhex(
            "45 0000002b"
            " 53 4552524f5200"
            " 78 ff00"
            " 56 4552524f5200"
            " 43 343250303100"
            " 5a 66757475726500"
            " 4d 6f6f707300"
            " 00"
        ),
        bytes.fromhex(
            "45 00000028"
            " 53 4552524f5200"
            " 56 4552524f5200"
            " 5a 66757475726500"
            " 43 343250303100"
            " 4d 6f6f707300"
            " 00"
            " 58 00000004"
        ),
    ],
    ids=[
        "unknown-in-the-middle",
        "unknown-first",
        "unknown-last",
        "two-unknown-one-not-utf8",
        "stream",
    ],
)
def test_error_response_with_an_unknown_field_type_decodes_without_that_field(data):
    encoding = TuskpyEncoding()

    decoded = encoding.decode(data)

    assert decoded == ErrorResponse(
        localized_severity="ERROR",
        severity="ERROR",
        code="42P01",
        message="oops",
    )


@pytest.mark.parametrize(
    "data",
    [
        bytes.fromhex(
            "45 0000001f 53 4552524f5200 56 4552524f5200 43 343250303100 4d 6f6f707300"
        ),
        bytes.fromhex(
            "45 0000001f"
            " 53 4552524f5200"
            " 56 4552524f5200"
            " 43 343250303100"
            " 4d 6f6f707300"
            " 58 00000004"
        ),
        bytes.fromhex(
            "45 0000001f"
            " 53 4552524f5200"
            " 56 4552524f5200"
            " 43 343250303100"
            " 4d 6f6f707300"
            " 00"
        ),
        bytes.fromhex(
            "45 00000027"
            " 53 4552524f5200"
            " 56 4552524f5200"
            " 43 343250303100"
            " 4d 6f6f707300"
            " 5a 66757475726500"
            " 58 00000004"
        ),
        bytes.fromhex("45 00000004"),
    ],
    ids=[
        "no-bytes-after-the-message",
        "stream",
        "zero-byte-after-the-message-end",
        "unknown-field-last-in-a-stream",
        "empty-payload",
    ],
)
def test_error_response_without_a_list_terminator_does_not_decode(data):
    encoding = TuskpyEncoding()

    with pytest.raises(WireEncodingError, match="field list has no terminator"):
        encoding.decode(data)


@pytest.mark.parametrize(
    ("data", "extra_bytes"),
    [
        (
            bytes.fromhex(
                "45 00000022"
                " 53 4552524f5200"
                " 56 4552524f5200"
                " 43 343250303100"
                " 4d 6f6f707300"
                " 00"
                " 5a 00"
            ),
            b"Z\x00",
        ),
        (
            bytes.fromhex(
                "45 00000021"
                " 53 4552524f5200"
                " 56 4552524f5200"
                " 43 343250303100"
                " 4d 6f6f707300"
                " 00"
                " 00"
            ),
            b"\x00",
        ),
        (
            bytes.fromhex(
                "45 00000026"
                " 53 4552524f5200"
                " 56 4552524f5200"
                " 43 343250303100"
                " 4d 6f6f707300"
                " 00"
                " 4d 6f6f707300"
            ),
            b"Moops\x00",
        ),
        (
            bytes.fromhex(
                "45 00000022"
                " 53 4552524f5200"
                " 56 4552524f5200"
                " 43 343250303100"
                " 4d 6f6f707300"
                " 00"
                " 5a 00"
                " 58 00000004"
            ),
            b"Z\x00",
        ),
    ],
    ids=[
        "unknown-field-after-the-terminator",
        "second-terminator",
        "known-field-after-the-terminator",
        "stream",
    ],
)
def test_error_response_with_bytes_after_the_list_terminator_does_not_decode(
    data, extra_bytes
):
    encoding = TuskpyEncoding()

    with pytest.raises(
        WireEncodingError,
        match=re.escape(f"field list ends before the message end: {extra_bytes!r}"),
    ):
        encoding.decode(data)


@pytest.mark.parametrize(
    ("data", "missing_field", "field_list"),
    [
        (
            bytes.fromhex(
                "45 0000001a 53 4552524f5200 56 4552524f5200 43 343250303100 00"
            ),
            "message",
            b"SERROR\x00VERROR\x00C42P01\x00\x00",
        ),
        (
            bytes.fromhex(
                "45 00000019 56 4552524f5200 43 343250303100 4d 6f6f707300 00"
            ),
            "localized severity",
            b"VERROR\x00C42P01\x00Moops\x00\x00",
        ),
        (
            bytes.fromhex(
                "45 00000019 53 4552524f5200 43 343250303100 4d 6f6f707300 00"
            ),
            "severity",
            b"SERROR\x00C42P01\x00Moops\x00\x00",
        ),
        (
            bytes.fromhex(
                "45 00000019 53 4552524f5200 56 4552524f5200 4d 6f6f707300 00"
            ),
            "code",
            b"SERROR\x00VERROR\x00Moops\x00\x00",
        ),
        (
            bytes.fromhex("45 00000012 53 4552524f5200 4d 6f6f707300 00"),
            "severity",
            b"SERROR\x00Moops\x00\x00",
        ),
        (
            bytes.fromhex("45 0000000d 5a 66757475726500 00"),
            "localized severity",
            b"Zfuture\x00\x00",
        ),
        (
            bytes.fromhex("45 00000005 00"),
            "localized severity",
            b"\x00",
        ),
        (
            bytes.fromhex(
                "45 0000001a"
                " 53 4552524f5200"
                " 56 4552524f5200"
                " 43 343250303100"
                " 00"
                " 58 00000004"
            ),
            "message",
            b"SERROR\x00VERROR\x00C42P01\x00\x00",
        ),
    ],
    ids=[
        "no-message",
        "no-localized-severity",
        "no-severity",
        "no-code",
        "no-severity-and-no-code",
        "only-unknown-fields",
        "empty-field-list",
        "stream",
    ],
)
def test_error_response_without_a_required_field_does_not_decode(
    data, missing_field, field_list
):
    encoding = TuskpyEncoding()

    with pytest.raises(
        WireEncodingError,
        match=re.escape(f"{missing_field} is missing: {field_list!r}"),
    ):
        encoding.decode(data)


@pytest.mark.parametrize(
    ("data", "field_bytes"),
    [
        (
            bytes.fromhex(
                "45 0000001e"
                " 53 4552524f5200"
                " 56 4552524f5200"
                " 43 343250303100"
                " 4d 6f6f7073"
            ),
            b"Moops",
        ),
        (
            bytes.fromhex(
                "45 00000026"
                " 53 4552524f5200"
                " 56 4552524f5200"
                " 43 343250303100"
                " 4d 6f6f707300"
                " 5a 667574757265"
            ),
            b"Zfuture",
        ),
        (
            bytes.fromhex(
                "45 0000001a 53 4552524f5200 56 4552524f5200 43 343250303100 4d"
            ),
            b"M",
        ),
        (
            bytes.fromhex("45 0000000a 53 4552524f52"),
            b"SERROR",
        ),
        (
            bytes.fromhex(
                "45 0000001e"
                " 53 4552524f5200"
                " 56 4552524f5200"
                " 43 343250303100"
                " 4d 6f6f7073"
                " 58 00000004"
            ),
            b"Moops",
        ),
    ],
    ids=[
        "known-field-last",
        "unknown-field-last",
        "field-type-byte-only",
        "only-field",
        "stream",
    ],
)
def test_error_response_with_a_field_text_without_its_terminator_does_not_decode(
    data, field_bytes
):
    encoding = TuskpyEncoding()

    with pytest.raises(
        WireEncodingError,
        match=re.escape(f"field text has no terminator: {field_bytes!r}"),
    ):
        encoding.decode(data)


@pytest.mark.parametrize(
    ("data", "field"),
    [
        (
            bytes.fromhex(
                "45 0000001c 53 ff00 56 4552524f5200 43 343250303100 4d 6f6f707300 00"
            ),
            "localized severity",
        ),
        (
            bytes.fromhex(
                "45 0000001c 53 4552524f5200 56 ff00 43 343250303100 4d 6f6f707300 00"
            ),
            "severity",
        ),
        (
            bytes.fromhex(
                "45 0000001c 53 4552524f5200 56 4552524f5200 43 ff00 4d 6f6f707300 00"
            ),
            "code",
        ),
        (
            bytes.fromhex(
                "45 0000001d 53 4552524f5200 56 4552524f5200 43 343250303100 4d ff00 00"
            ),
            "message",
        ),
    ],
    ids=["localized-severity", "severity", "code", "message"],
)
def test_error_response_with_a_field_text_that_is_not_utf8_does_not_decode(data, field):
    encoding = TuskpyEncoding()

    with pytest.raises(
        WireEncodingError,
        match=re.escape(f"{field} must be UTF-8: {b'\xff'!r}"),
    ):
        encoding.decode(data)


@pytest.mark.parametrize(
    ("data", "error_text"),
    [
        (
            bytes.fromhex(
                "45 00000020"
                " 53 4552524f5200"
                " 56 4552524f5200"
                " 43 343250303100"
                " 00"
                " 4d 6f6f707300"
            ),
            "field list ends before the message end: b'Moops\\x00'",
        ),
        (
            bytes.fromhex(
                "45 00000019 53 4552524f5200 56 4552524f5200 43 343250303100"
            ),
            "field list has no terminator: b'SERROR\\x00VERROR\\x00C42P01\\x00'",
        ),
    ],
    ids=["field-after-the-list-terminator", "no-list-terminator"],
)
def test_error_response_with_a_bad_field_list_reports_the_list_before_a_missing_field(
    data, error_text
):
    encoding = TuskpyEncoding()

    with pytest.raises(WireEncodingError, match=re.escape(error_text)):
        encoding.decode(data)


def test_startup_message_has_the_postgresql_bytes_and_survives_a_round_trip():
    encoding = TuskpyEncoding()
    message = StartupMessage(protocol_version=196608, parameters=(("user", "tusk"),))

    data = encoding.encode_startup(message)
    decoded = encoding.decode_startup(data)

    assert data == bytes.fromhex("00000013 00030000 7573657200 7475736b00 00")
    assert decoded == message


@pytest.mark.parametrize(
    ("data", "list_bytes"),
    [
        (
            bytes.fromhex("00000012 00030000 7573657200 7475736b00"),
            b"user\x00tusk\x00",
        ),
        (
            bytes.fromhex("00000012 00030000 7573657200 7475736b00 00"),
            b"user\x00tusk\x00",
        ),
        (bytes.fromhex("00000008 00030000"), b""),
    ],
    ids=[
        "no-bytes-after-the-message",
        "zero-byte-after-the-message-end",
        "version-only",
    ],
)
def test_startup_message_without_a_list_terminator_does_not_decode(data, list_bytes):
    encoding = TuskpyEncoding()

    with pytest.raises(
        WireEncodingError,
        match=re.escape(f"parameter list has no terminator: {list_bytes!r}"),
    ):
        encoding.decode_startup(data)


@pytest.mark.parametrize(
    ("data", "extra_bytes"),
    [
        (
            bytes.fromhex("00000016 00030000 7573657200 7475736b00 00 787900"),
            b"xy\x00",
        ),
        (
            bytes.fromhex("00000014 00030000 7573657200 7475736b00 00 00"),
            b"\x00",
        ),
        (bytes.fromhex("0000000a 00030000 00 00"), b"\x00"),
    ],
    ids=[
        "text-after-the-list",
        "second-list-terminator",
        "empty-list-with-a-second-terminator",
    ],
)
def test_startup_message_with_bytes_after_the_list_terminator_does_not_decode(
    data, extra_bytes
):
    encoding = TuskpyEncoding()

    with pytest.raises(
        WireEncodingError,
        match=re.escape(f"parameter list ends before the message end: {extra_bytes!r}"),
    ):
        encoding.decode_startup(data)


@pytest.mark.parametrize(
    ("data", "parameters"),
    [
        (
            bytes.fromhex("00000013 00030000 7573657200 7475736b00 00 58 00000004"),
            (("user", "tusk"),),
        ),
        (
            bytes.fromhex("00000013 00030000 7573657200 7475736b00 00 00"),
            (("user", "tusk"),),
        ),
        (bytes.fromhex("00000009 00030000 00 787900"), ()),
    ],
    ids=["next-message", "zero-byte", "empty-list"],
)
def test_startup_message_followed_by_more_bytes_decodes(data, parameters):
    encoding = TuskpyEncoding()

    decoded = encoding.decode_startup(data)

    assert decoded == StartupMessage(protocol_version=196608, parameters=parameters)


@pytest.mark.parametrize(
    ("data", "major_version"),
    [
        (bytes.fromhex("00000008 04d2162e"), 1234),
        (bytes.fromhex("00000009 00020000 00"), 2),
        (bytes.fromhex("00000009 00040000 00"), 4),
    ],
    ids=["cancel-code", "version-2.0", "version-4.0"],
)
def test_startup_message_with_a_major_version_that_is_not_3_does_not_decode(
    data, major_version
):
    encoding = TuskpyEncoding()

    with pytest.raises(
        WireEncodingError,
        match=re.escape(f"major protocol version is not 3: {major_version}"),
    ):
        encoding.decode_startup(data)


@pytest.mark.parametrize(
    ("data", "protocol_version"),
    [
        (bytes.fromhex("00000009 00030002 00"), 196610),
        (bytes.fromhex("00000009 0003ffff 00"), 262143),
    ],
    ids=["version-3.2", "version-3.65535"],
)
def test_startup_message_with_any_minor_version_decodes(data, protocol_version):
    encoding = TuskpyEncoding()

    decoded = encoding.decode_startup(data)

    assert decoded == StartupMessage(protocol_version=protocol_version, parameters=())


@pytest.mark.parametrize(
    ("data", "error_text"),
    [
        (
            bytes.fromhex("0000000c 00030000 75736572"),
            "parameter name has no terminator: b'user'",
        ),
        (
            bytes.fromhex("0000000c 00030000 75736572 00"),
            "parameter name has no terminator: b'user'",
        ),
        (
            bytes.fromhex("00000014 00030000 7573657200 7475736b00 6462"),
            "parameter name has no terminator: b'db'",
        ),
        (
            bytes.fromhex("00000011 00030000 7573657200 7475736b"),
            "parameter value has no terminator: b'tusk'",
        ),
        (
            bytes.fromhex("0000000d 00030000 7573657200"),
            "parameter value has no terminator: b''",
        ),
    ],
    ids=[
        "name",
        "name-terminator-after-the-message-end",
        "name-of-the-second-pair",
        "value",
        "value-starts-at-the-message-end",
    ],
)
def test_startup_message_with_a_text_without_its_terminator_does_not_decode(
    data, error_text
):
    encoding = TuskpyEncoding()

    with pytest.raises(WireEncodingError, match=re.escape(error_text)):
        encoding.decode_startup(data)


@pytest.mark.parametrize(
    ("data", "error_text"),
    [
        (
            bytes.fromhex("00000010 00030000 c300 7475736b00 00"),
            "parameter name must be UTF-8: b'\\xc3'",
        ),
        (
            bytes.fromhex("00000013 00030000 75ff657200 7475736b00 00"),
            "parameter name must be UTF-8: b'u\\xffer'",
        ),
        (
            bytes.fromhex("00000010 00030000 7573657200 c300 00"),
            "parameter value must be UTF-8: b'\\xc3'",
        ),
        (
            bytes.fromhex("0000001a 00030000 7573657200 7475736b00 646200 61ff6200 00"),
            "parameter value must be UTF-8: b'a\\xffb'",
        ),
    ],
    ids=[
        "name-truncated-sequence",
        "name-invalid-byte",
        "value-truncated-sequence",
        "value-of-the-second-pair",
    ],
)
def test_startup_message_with_a_text_that_is_not_utf8_does_not_decode(data, error_text):
    encoding = TuskpyEncoding()

    with pytest.raises(WireEncodingError, match=re.escape(error_text)):
        encoding.decode_startup(data)


@pytest.mark.parametrize(
    ("parameters", "error_text"),
    [
        (
            (("us\x00er", "tusk"),),
            "parameter name contains a zero byte: 'us\\x00er'",
        ),
        (
            (("\x00", "tusk"),),
            "parameter name contains a zero byte: '\\x00'",
        ),
        (
            (("user", "tu\x00sk"),),
            "parameter value contains a zero byte: 'tu\\x00sk'",
        ),
        (
            (("user", "tusk"), ("db", "a\x00")),
            "parameter value contains a zero byte: 'a\\x00'",
        ),
    ],
    ids=[
        "name-inside",
        "name-only-zero-byte",
        "value-inside",
        "value-of-the-second-pair",
    ],
)
def test_startup_message_with_a_zero_byte_inside_a_text_does_not_encode(
    parameters, error_text
):
    encoding = TuskpyEncoding()
    message = StartupMessage(protocol_version=196608, parameters=parameters)

    with pytest.raises(WireEncodingError, match=re.escape(error_text)):
        encoding.encode_startup(message)


@pytest.mark.parametrize(
    "parameters",
    [
        (("", "tusk"),),
        (("user", "tusk"), ("", "tusk")),
    ],
    ids=["first-pair", "second-pair"],
)
def test_startup_message_with_an_empty_parameter_name_does_not_encode(parameters):
    encoding = TuskpyEncoding()
    message = StartupMessage(protocol_version=196608, parameters=parameters)

    with pytest.raises(
        WireEncodingError, match=re.escape("parameter name is empty: ''")
    ):
        encoding.encode_startup(message)


@pytest.mark.parametrize(
    ("protocol_version", "error_text"),
    [
        (2**31, "protocol version must be an Int32: 2147483648"),
        (-(2**31) - 1, "protocol version must be an Int32: -2147483649"),
    ],
    ids=["above", "below"],
)
def test_startup_message_with_a_protocol_version_out_of_the_int32_range_does_not_encode(
    protocol_version, error_text
):
    encoding = TuskpyEncoding()
    message = StartupMessage(protocol_version=protocol_version, parameters=())

    with pytest.raises(WireEncodingError, match=re.escape(error_text)):
        encoding.encode_startup(message)


@pytest.mark.parametrize(
    ("data", "length"),
    [
        (bytes.fromhex("ffffffff 00030000 7573657200 7475736b00 00"), -1),
        (bytes.fromhex("00000000 00030000 7573657200 7475736b00 00"), 0),
        (bytes.fromhex("00000007 00030000 7573657200 7475736b00 00"), 7),
        (bytes.fromhex("00000004"), 4),
    ],
    ids=["negative", "zero", "7", "length-field-only"],
)
def test_startup_message_with_a_length_below_8_does_not_decode(data, length):
    encoding = TuskpyEncoding()

    with pytest.raises(
        WireEncodingError,
        match=re.escape(f"StartupMessage length is below 8: {length}"),
    ):
        encoding.decode_startup(data)


@pytest.mark.parametrize(
    ("data", "length"),
    [
        (bytes.fromhex("00002715 00030000 7573657200 7475736b00 00"), 10005),
        (bytes.fromhex("7fffffff 00030000 7573657200 7475736b00 00"), 2**31 - 1),
    ],
    ids=["10005", "int32-max"],
)
def test_startup_message_with_a_length_above_10004_does_not_decode(data, length):
    encoding = TuskpyEncoding()

    with pytest.raises(
        WireEncodingError,
        match=re.escape(f"StartupMessage length is above 10004: {length}"),
    ):
        encoding.decode_startup(data)


@pytest.mark.parametrize(
    ("data", "error_text"),
    [
        pytest.param(b"", "message header is incomplete: 5 bytes missing", id="empty"),
        pytest.param(
            bytes.fromhex("51 0000"),
            "Query message header is incomplete: 2 bytes missing",
            id="cut-header",
        ),
        pytest.param(
            bytes.fromhex("44 00000006 01"),
            "DataRow message is incomplete: 1 bytes missing",
            id="cut-message",
        ),
    ],
)
def test_incomplete_bytes_do_not_decode(data, error_text):
    encoding = TuskpyEncoding()

    with pytest.raises(WireEncodingError, match=f"^{re.escape(error_text)}$"):
        encoding.decode(data)


@pytest.mark.parametrize(
    ("data", "error_text"),
    [
        pytest.param(
            bytes.fromhex("0000"),
            "StartupMessage header is incomplete: 2 bytes missing",
            id="cut-header",
        ),
        pytest.param(
            bytes.fromhex("00000008"),
            "StartupMessage is incomplete: 4 bytes missing",
            id="cut-message",
        ),
        pytest.param(
            bytes.fromhex("000000080003"),
            "StartupMessage is incomplete: 2 bytes missing",
            id="cut-protocol-version",
        ),
        pytest.param(
            bytes.fromhex("00000008000300"),
            "StartupMessage is incomplete: 1 bytes missing",
            id="cut-message-by-one-byte",
        ),
        pytest.param(
            bytes.fromhex("000000"),
            "StartupMessage header is incomplete: 1 bytes missing",
            id="cut-header-by-one-byte",
        ),
    ],
)
def test_incomplete_startup_bytes_do_not_decode(data, error_text):
    encoding = TuskpyEncoding()

    with pytest.raises(WireEncodingError, match=f"^{re.escape(error_text)}$"):
        encoding.decode_startup(data)
