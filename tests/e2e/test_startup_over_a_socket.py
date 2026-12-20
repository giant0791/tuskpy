import socket
import sys

from tuskpy.protocol import (
    AuthenticationOk,
    ReadyForQuery,
    StartupMessage,
    TuskpyEncoding,
)

STARTUP_MESSAGE = StartupMessage(196608, (("user", "alice"),))
REPLY_SIZE = 9 + 6  # AuthenticationOk + ReadyForQuery
SOCKET_TIMEOUT_SECONDS = 10

# The child process reads the socket and gives each chunk to a stream decoder.
# It replies AuthenticationOk and ReadyForQuery only if it decodes exactly the
# expected StartupMessage. Otherwise it closes the connection without a reply.
BACKEND_SCRIPT = f"""
import signal
import socket
import sys
import time

from tuskpy.protocol import (
    AuthenticationOk,
    ReadyForQuery,
    StreamDecoder,
    TuskpyEncoding,
)

signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
encoding = TuskpyEncoding()
decoder = StreamDecoder()

with socket.create_server(("127.0.0.1", 0)) as server:
    print(f"listening on 127.0.0.1:{{server.getsockname()[1]}}", flush=True)
    connection, _ = server.accept()
    with connection:
        messages = []
        while not messages:
            chunk = connection.recv(4096)
            if not chunk:
                decoder.end_of_stream()
                break
            decoder.feed(chunk)
            messages = list(decoder.get_messages())
        if repr(messages) == {repr([STARTUP_MESSAGE])!r}:
            connection.sendall(
                encoding.encode(AuthenticationOk())
                + encoding.encode(ReadyForQuery("I"))
            )

time.sleep(30)
"""


def test_backend_process_decodes_a_startup_message_from_a_socket(start_server):
    # Arrange
    port = start_server([sys.executable, "-c", BACKEND_SCRIPT])
    encoding = TuskpyEncoding()

    # Act
    with socket.create_connection(
        ("127.0.0.1", port), timeout=SOCKET_TIMEOUT_SECONDS
    ) as connection:
        connection.sendall(encoding.encode_startup(STARTUP_MESSAGE))
        with connection.makefile("rb") as reader:
            reply = reader.read(REPLY_SIZE)

    # Assert
    assert encoding.decode(reply[:9]) == AuthenticationOk()
    assert encoding.decode(reply[9:]) == ReadyForQuery("I")
