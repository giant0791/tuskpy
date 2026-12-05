from hypothesis import given
from hypothesis import strategies as st

from tuskpy.protocol import (
    AuthenticationOk,
    CommandComplete,
    Query,
    ReadyForQuery,
    Terminate,
)
from tuskpy.protocol.encoding import Message, TuskpyEncoding


def texts_without_a_zero_byte() -> st.SearchStrategy[str]:
    """Make texts without a zero byte.

    The UTF-8 codec stops surrogates, because UTF-8 cannot encode them.
    """
    return st.text(alphabet=st.characters(codec="utf-8", exclude_characters="\x00"))


def typed_messages() -> st.SearchStrategy[Message]:
    """Make a typed message.

    - ReadyForQuery with all transaction_status values
    - Terminate
    - AuthenticationOk
    - Query with any text without a zero byte
    - CommandComplete with any text without a zero byte
    """
    return st.one_of(
        st.just(Terminate()),
        st.just(AuthenticationOk()),
        st.builds(ReadyForQuery, transaction_status=st.sampled_from("ITE")),
        st.builds(Query, query_string=texts_without_a_zero_byte()),
        st.builds(CommandComplete, command_tag=texts_without_a_zero_byte()),
    )


@given(typed_messages())
def test_any_typed_message_survives_a_round_trip(message):
    encoding = TuskpyEncoding()

    decoded = encoding.decode(encoding.encode(message))

    assert decoded == message
