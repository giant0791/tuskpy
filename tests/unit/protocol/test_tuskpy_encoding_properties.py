from itertools import pairwise

import pytest
from hypothesis import example, given
from hypothesis import strategies as st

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
    StreamDecoder,
    Terminate,
    WireEncodingError,
)
from tuskpy.protocol.encoding import (
    MAJOR_VERSION_SUPPORTED,
    MAX_INT16,
    MAX_INT32,
    MIN_INT16,
    MIN_INT32,
    Message,
    TuskpyEncoding,
)


def texts_without_a_zero_byte(min_size: int = 0) -> st.SearchStrategy[str]:
    """Make texts without a zero byte.

    The UTF-8 codec stops surrogates, because UTF-8 cannot encode them.
    """
    return st.text(
        alphabet=st.characters(codec="utf-8", exclude_characters="\x00"),
        min_size=min_size,
    )


def int16s() -> st.SearchStrategy[int]:
    """Make Int16 values, from -2**15 to 2**15 - 1."""
    return st.integers(min_value=-(2**15), max_value=2**15 - 1)


def int32s() -> st.SearchStrategy[int]:
    """Make Int32 values, from -2**31 to 2**31 - 1."""
    return st.integers(min_value=-(2**31), max_value=2**31 - 1)


def protocol_versions() -> st.SearchStrategy[int]:
    """Make protocol versions with major version 3 and minor version 0 to 2**16 - 1."""
    minor_versions = st.integers(min_value=0, max_value=2**16 - 1)
    return minor_versions.map(lambda minor: (MAJOR_VERSION_SUPPORTED << 16) | minor)


def field_descriptions() -> st.SearchStrategy[FieldDescription]:
    """Make a field description."""
    return st.builds(
        FieldDescription,
        name=texts_without_a_zero_byte(),
        table_oid=int32s(),
        column_attribute_number=int16s(),
        type_oid=int32s(),
        type_size=int16s(),
        type_modifier=int32s(),
        format_code=int16s(),
    )


def parameter_pairs() -> st.SearchStrategy[tuple[str, str]]:
    """Make a pair of parameter name and value for StartupMessage.

    The name is not empty, and the value can be empty.
    """
    return st.tuples(texts_without_a_zero_byte(min_size=1), texts_without_a_zero_byte())


def startup_messages() -> st.SearchStrategy[StartupMessage]:
    """Make a startup message.

    - protocol_version with major version 3 and any minor version
    - parameters: any list of pairs, also an empty list
    """
    return st.builds(
        StartupMessage,
        protocol_version=protocol_versions(),
        parameters=st.lists(parameter_pairs()).map(tuple),
    )


def typed_messages() -> st.SearchStrategy[Message]:
    """Make a typed message.

    - ReadyForQuery with all transaction_status values
    - Terminate
    - AuthenticationOk
    - Query with any text without a zero byte
    - CommandComplete with any text without a zero byte
    - RowDescription with any list of field descriptions, also an empty list
    - DataRow with any list of values: bytes (also b"") or None (NULL)
    - ErrorResponse with any text without a zero byte for all its string fields
    """
    return (
        st.just(Terminate())
        | st.just(AuthenticationOk())
        | st.builds(ReadyForQuery, transaction_status=st.sampled_from("ITE"))
        | st.builds(Query, query_string=texts_without_a_zero_byte())
        | st.builds(CommandComplete, command_tag=texts_without_a_zero_byte())
        | st.builds(RowDescription, fields=st.lists(field_descriptions()).map(tuple))
        | st.builds(DataRow, values=st.lists(st.none() | st.binary()).map(tuple))
        | st.builds(
            ErrorResponse,
            localized_severity=texts_without_a_zero_byte(),
            severity=texts_without_a_zero_byte(),
            code=texts_without_a_zero_byte(),
            message=texts_without_a_zero_byte(),
        )
    )


@given(typed_messages())
@example(RowDescription(fields=()))
@example(DataRow(values=()))
@example(
    RowDescription(
        fields=(
            FieldDescription(
                name="id",
                table_oid=MAX_INT32,
                column_attribute_number=MAX_INT16,
                type_oid=MAX_INT32,
                type_size=MAX_INT16,
                type_modifier=MAX_INT32,
                format_code=MAX_INT16,
            ),
        )
    )
)
@example(
    RowDescription(
        fields=(
            FieldDescription(
                name="id",
                table_oid=MIN_INT32,
                column_attribute_number=MIN_INT16,
                type_oid=MIN_INT32,
                type_size=MIN_INT16,
                type_modifier=MIN_INT32,
                format_code=MIN_INT16,
            ),
        )
    )
)
def test_any_typed_message_survives_a_round_trip(message):
    encoding = TuskpyEncoding()

    decoded = encoding.decode(encoding.encode(message))

    assert decoded == message


@given(startup_messages())
@example(StartupMessage(protocol_version=196608, parameters=()))
def test_any_startup_message_survives_a_round_trip(message):
    encoding = TuskpyEncoding()

    decoded = encoding.decode_startup(encoding.encode_startup(message))

    assert decoded == message


@given(typed_messages(), st.data())
def test_any_strict_prefix_of_a_typed_message_does_not_decode(message, data):
    encoding = TuskpyEncoding()
    message_bytes = encoding.encode(message)
    prefix_size = data.draw(st.integers(min_value=0, max_value=len(message_bytes) - 1))

    with pytest.raises(WireEncodingError, match="is incomplete"):
        encoding.decode(message_bytes[:prefix_size])


@given(startup_messages(), st.data())
def test_any_strict_prefix_of_a_startup_message_does_not_decode(message, data):
    encoding = TuskpyEncoding()
    message_bytes = encoding.encode_startup(message)
    prefix_size = data.draw(st.integers(min_value=0, max_value=len(message_bytes) - 1))

    with pytest.raises(WireEncodingError, match="is incomplete"):
        encoding.decode_startup(message_bytes[:prefix_size])


@given(startup_messages(), st.lists(typed_messages()), st.data())
def test_stream_decoder_gives_the_same_messages_for_any_split(startup, typed, data):
    encoding = TuskpyEncoding()
    typed_messages_bytes = b"".join(encoding.encode(m) for m in typed)
    stream = encoding.encode_startup(startup) + typed_messages_bytes
    decoder = StreamDecoder()
    # split_positions say where to cut
    split_positions = sorted(
        data.draw(st.lists(st.integers(min_value=0, max_value=len(stream))))
    )
    # bounds say where each chunk starts and ends.
    # They must always cover the full stream.
    bounds = [0, *split_positions, len(stream)]

    messages = []
    for start, end in pairwise(bounds):
        decoder.feed(stream[start:end])
        messages.extend(decoder.get_messages())
    decoder.end_of_stream()

    assert messages == [startup, *typed]
