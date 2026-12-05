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
    Terminate,
)
from tuskpy.protocol.encoding import Message, TuskpyEncoding


def texts_without_a_zero_byte() -> st.SearchStrategy[str]:
    """Make texts without a zero byte.

    The UTF-8 codec stops surrogates, because UTF-8 cannot encode them.
    """
    return st.text(alphabet=st.characters(codec="utf-8", exclude_characters="\x00"))


def int16s() -> st.SearchStrategy[int]:
    """Make Int16 values, from -2**15 to 2**15 - 1."""
    return st.integers(min_value=-(2**15), max_value=2**15 - 1)


def int32s() -> st.SearchStrategy[int]:
    """Make Int32 values, from -2**31 to 2**31 - 1."""
    return st.integers(min_value=-(2**31), max_value=2**31 - 1)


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
def test_any_typed_message_survives_a_round_trip(message):
    encoding = TuskpyEncoding()

    decoded = encoding.decode(encoding.encode(message))

    assert decoded == message
