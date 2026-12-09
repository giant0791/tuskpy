from tuskpy.protocol import Query, StartupMessage, StreamDecoder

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
