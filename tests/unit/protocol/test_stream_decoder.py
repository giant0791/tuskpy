import pytest

from tuskpy.protocol import (
    Query,
    StartupMessage,
    StreamDecoder,
    Terminate,
    WireEncodingError,
)

STARTUP_MESSAGE = StartupMessage(196608, (("user", "alice"),))
STARTUP_MESSAGE_BYTES = bytes.fromhex(
    "00 00 00 14"  # length: 20
    " 00 03 00 00"  # protocol version: 3.0
    " 75 73 65 72 00"  # "user\0"
    " 61 6c 69 63 65 00"  # "alice\0"
    " 00"  # terminator
)

QUERY = Query("SELECT 1")
QUERY_BYTES = bytes.fromhex(
    "51"  # type: 'Q'
    " 00 00 00 0d"  # length: 13
    " 53 45 4c 45 43 54 20 31 00"  # "SELECT 1\0"
)

TERMINATE = Terminate()
TERMINATE_BYTES = bytes.fromhex(
    "58"  # type: 'X'
    " 00 00 00 04"  # length: 4, only the length field, no body
)

LENGTH_BELOW_4_BYTES = bytes.fromhex(
    "51"  # type: 'Q'
    " 00 00 00 03"  # length: 3, below the size of the length field
)

UNKNOWN_TYPE_BYTES = bytes.fromhex(
    "70"  # type: 'p', unknown to tuskpy
    " 00 00 00 04"  # length: 4
)

UNKNOWN_TYPE_LENGTH_BELOW_4_BYTES = bytes.fromhex(
    "70"  # type: 'p', unknown to tuskpy
    " 00 00 00 03"  # length: 3, below 4: the type error wins
)


def test_stream_decoder_gives_the_startup_message_from_one_complete_chunk():
    decoder = StreamDecoder()

    decoder.feed(STARTUP_MESSAGE_BYTES)
    messages = list(decoder.get_messages())

    assert messages == [STARTUP_MESSAGE]


def test_stream_decoder_gives_each_message_only_once():
    decoder = StreamDecoder()
    decoder.feed(STARTUP_MESSAGE_BYTES)
    first_messages = list(decoder.get_messages())

    second_messages = list(decoder.get_messages())

    assert first_messages == [STARTUP_MESSAGE]
    assert second_messages == []


def test_stream_decoder_gives_each_message_from_one_chunk_in_wire_order():
    decoder = StreamDecoder()

    decoder.feed(STARTUP_MESSAGE_BYTES + QUERY_BYTES)
    messages = list(decoder.get_messages())

    assert messages == [STARTUP_MESSAGE, QUERY]


@pytest.mark.parametrize(
    "split_position",
    [
        pytest.param(2, id="in the length field"),
        pytest.param(10, id="after the length field"),
    ],
)
def test_stream_decoder_gives_a_split_message_only_when_it_is_complete(
    split_position: int,
):
    decoder = StreamDecoder()
    first_part = STARTUP_MESSAGE_BYTES[:split_position]
    second_part = STARTUP_MESSAGE_BYTES[split_position:]

    decoder.feed(first_part)
    messages_before = list(decoder.get_messages())
    decoder.feed(second_part)
    messages_after = list(decoder.get_messages())

    assert messages_before == []
    assert messages_after == [STARTUP_MESSAGE]


@pytest.mark.parametrize(
    "split_position",
    [
        pytest.param(3, id="in the header"),
        pytest.param(8, id="after the header"),
    ],
)
def test_stream_decoder_gives_a_split_typed_message_only_when_it_is_complete(
    split_position: int,
):
    decoder = StreamDecoder()
    first_part = STARTUP_MESSAGE_BYTES + QUERY_BYTES[:split_position]
    second_part = QUERY_BYTES[split_position:]

    decoder.feed(first_part)
    messages_before = list(decoder.get_messages())
    decoder.feed(second_part)
    messages_after = list(decoder.get_messages())

    assert messages_before == [STARTUP_MESSAGE]
    assert messages_after == [QUERY]


def test_stream_decoder_gives_a_typed_message_with_no_body():
    decoder = StreamDecoder()

    decoder.feed(STARTUP_MESSAGE_BYTES + TERMINATE_BYTES)
    messages = list(decoder.get_messages())

    assert messages == [STARTUP_MESSAGE, TERMINATE]


@pytest.mark.parametrize(
    ("bad_bytes", "error_pattern"),
    [
        pytest.param(
            LENGTH_BELOW_4_BYTES,
            r"^Query message length is below 4: 3$",
            id="length-below-4",
        ),
        pytest.param(
            UNKNOWN_TYPE_BYTES,
            r"^unknown message type: 'p'$",
            id="unknown-type-byte",
        ),
        pytest.param(
            UNKNOWN_TYPE_LENGTH_BELOW_4_BYTES,
            r"^unknown message type: 'p'$",
            id="unknown-type-byte-and-length-below-4",
        ),
    ],
)
def test_stream_decoder_gives_the_messages_before_a_wire_encoding_error(
    bad_bytes: bytes, error_pattern: str
):
    decoder = StreamDecoder()
    decoder.feed(STARTUP_MESSAGE_BYTES + bad_bytes)
    messages = decoder.get_messages()

    first_message = next(messages)

    assert first_message == STARTUP_MESSAGE
    with pytest.raises(WireEncodingError, match=error_pattern):
        next(messages)


def test_stream_decoder_gives_the_same_error_again_after_a_length_below_4():
    decoder = StreamDecoder()
    decoder.feed(STARTUP_MESSAGE_BYTES + LENGTH_BELOW_4_BYTES)
    with pytest.raises(WireEncodingError):
        list(decoder.get_messages())

    messages = decoder.get_messages()

    with pytest.raises(
        WireEncodingError, match=r"^Query message length is below 4: 3$"
    ):
        next(messages)


@pytest.mark.parametrize(
    "length",
    [
        pytest.param(-1, id="negative"),
        pytest.param(0, id="zero"),
        pytest.param(7, id="7"),
    ],
)
def test_stream_decoder_rejects_a_startup_message_length_below_8(length: int):
    decoder = StreamDecoder()
    decoder.feed(length.to_bytes(4, "big", signed=True) + STARTUP_MESSAGE_BYTES[4:])
    messages = decoder.get_messages()

    with pytest.raises(
        WireEncodingError, match=rf"^StartupMessage length is below 8: {length}$"
    ):
        next(messages)


@pytest.mark.parametrize(
    "length",
    [
        pytest.param(10005, id="10005"),
        pytest.param(2**31 - 1, id="int32-max"),
    ],
)
def test_stream_decoder_rejects_a_startup_message_length_above_10004(length: int):
    decoder = StreamDecoder()
    decoder.feed(length.to_bytes(4, "big", signed=True) + STARTUP_MESSAGE_BYTES[4:])
    messages = decoder.get_messages()

    with pytest.raises(
        WireEncodingError, match=rf"^StartupMessage length is above 10004: {length}$"
    ):
        next(messages)


def test_stream_decoder_gives_a_startup_message_with_the_length_10004():
    value = "a" * 9989
    decoder = StreamDecoder()
    decoder.feed(
        (10004).to_bytes(4, "big")  # length: 10004, the maximum
        + STARTUP_MESSAGE_BYTES[4:8]  # protocol version: 3.0
        + b"user\x00"
        + value.encode()
        + b"\x00"  # end of the value
        + b"\x00"  # terminator
    )

    messages = list(decoder.get_messages())

    assert messages == [StartupMessage(196608, (("user", value),))]


@pytest.mark.parametrize(
    ("complete", "part"),
    [
        pytest.param(b"", STARTUP_MESSAGE_BYTES[:5], id="startup-message-part"),
        pytest.param(STARTUP_MESSAGE_BYTES, QUERY_BYTES[:3], id="header-part"),
        pytest.param(STARTUP_MESSAGE_BYTES, QUERY_BYTES[:-1], id="body-part"),
    ],
)
def test_end_of_stream_rejects_a_message_that_is_not_complete(
    complete: bytes, part: bytes
):
    decoder = StreamDecoder()
    decoder.feed(complete + part)
    list(decoder.get_messages())

    with pytest.raises(
        WireEncodingError,
        match=rf"^stream ends inside a message: {len(part)} bytes left$",
    ):
        decoder.end_of_stream()


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(STARTUP_MESSAGE_BYTES, id="startup-message"),
        pytest.param(STARTUP_MESSAGE_BYTES + QUERY_BYTES, id="startup-and-query"),
    ],
)
def test_end_of_stream_accepts_complete_messages_that_are_not_read(data: bytes):
    decoder = StreamDecoder()
    decoder.feed(data)

    decoder.end_of_stream()


def test_stream_decoder_gives_the_messages_that_are_not_read_after_end_of_stream():
    decoder = StreamDecoder()
    decoder.feed(STARTUP_MESSAGE_BYTES + QUERY_BYTES)
    decoder.end_of_stream()

    messages = list(decoder.get_messages())

    assert messages == [STARTUP_MESSAGE, QUERY]


@pytest.mark.parametrize(
    ("complete", "part"),
    [
        pytest.param(STARTUP_MESSAGE_BYTES, QUERY_BYTES[:3], id="header-part"),
        pytest.param(STARTUP_MESSAGE_BYTES, QUERY_BYTES[:-1], id="body-part"),
        pytest.param(
            STARTUP_MESSAGE_BYTES + QUERY_BYTES,
            QUERY_BYTES[:3],
            id="two-messages-then-header-part",
        ),
    ],
)
def test_end_of_stream_rejects_a_cut_message_after_messages_that_are_not_read(
    complete: bytes, part: bytes
):
    decoder = StreamDecoder()
    decoder.feed(complete + part)

    with pytest.raises(
        WireEncodingError,
        match=rf"^stream ends inside a message: {len(part)} bytes left$",
    ):
        decoder.end_of_stream()


@pytest.mark.parametrize(
    "length",
    [
        pytest.param(-1, id="negative"),
        pytest.param(0, id="zero"),
        pytest.param(7, id="7"),
    ],
)
def test_end_of_stream_rejects_a_startup_message_length_below_8(length: int):
    decoder = StreamDecoder()
    decoder.feed(length.to_bytes(4, "big", signed=True) + STARTUP_MESSAGE_BYTES[4:])

    with pytest.raises(
        WireEncodingError, match=rf"^StartupMessage length is below 8: {length}$"
    ):
        decoder.end_of_stream()


def test_end_of_stream_rejects_a_typed_message_length_below_4():
    decoder = StreamDecoder()
    decoder.feed(STARTUP_MESSAGE_BYTES + LENGTH_BELOW_4_BYTES)

    with pytest.raises(
        WireEncodingError, match=r"^Query message length is below 4: 3$"
    ):
        decoder.end_of_stream()


def test_end_of_stream_rejects_an_unknown_type_byte():
    decoder = StreamDecoder()
    decoder.feed(STARTUP_MESSAGE_BYTES + UNKNOWN_TYPE_BYTES)

    with pytest.raises(WireEncodingError, match=r"^unknown message type: 'p'$"):
        decoder.end_of_stream()


def test_stream_decoder_rejects_feed_after_end_of_stream():
    decoder = StreamDecoder()
    decoder.feed(STARTUP_MESSAGE_BYTES)
    decoder.end_of_stream()

    with pytest.raises(RuntimeError, match=r"^feed\(\) after end_of_stream\(\)$"):
        decoder.feed(QUERY_BYTES)


def test_stream_decoder_rejects_a_second_end_of_stream():
    decoder = StreamDecoder()
    decoder.feed(STARTUP_MESSAGE_BYTES)
    decoder.end_of_stream()

    with pytest.raises(
        RuntimeError, match=r"^end_of_stream\(\) after end_of_stream\(\)$"
    ):
        decoder.end_of_stream()


def test_stream_decoder_rejects_feed_after_end_of_stream_that_raises():
    decoder = StreamDecoder()
    decoder.feed(STARTUP_MESSAGE_BYTES + QUERY_BYTES[:3])
    with pytest.raises(WireEncodingError):
        decoder.end_of_stream()

    with pytest.raises(RuntimeError, match=r"^feed\(\) after end_of_stream\(\)$"):
        decoder.feed(QUERY_BYTES[3:])
