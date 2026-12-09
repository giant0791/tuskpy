from tuskpy.protocol import StartupMessage, StreamDecoder


def test_stream_decoder_gives_the_startup_message_from_one_complete_chunk():
    decoder = StreamDecoder()
    chunk = bytes.fromhex(
        "00 00 00 14"  # length: 20
        " 00 03 00 00"  # protocol version: 3.0
        " 75 73 65 72 00"  # "user\0"
        " 61 6c 69 63 65 00"  # "alice\0"
        " 00"  # terminator
    )

    decoder.feed(chunk)
    messages = list(decoder.get_messages())

    assert messages == [StartupMessage(196608, (("user", "alice"),))]
