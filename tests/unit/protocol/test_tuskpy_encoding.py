import pytest

from tuskpy.protocol import (
    AuthenticationOk,
    CommandComplete,
    DataRow,
    FieldDescription,
    Query,
    ReadyForQuery,
    RowDescription,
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
