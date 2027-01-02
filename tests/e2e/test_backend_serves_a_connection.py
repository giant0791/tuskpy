import socket
import struct
import sys

from tuskpy.protocol import (
    AuthenticationOk,
    ErrorResponse,
    Query,
    ReadyForQuery,
    StartupMessage,
    Terminate,
    TuskpyEncoding,
)

SOCKET_TIMEOUT_SECONDS = 10
ENCODING = TuskpyEncoding()

# The child process is the backend. It serves one connection.
BACKEND_SCRIPT = """
import socket
import signal
import sys
from tuskpy.server.backend import serve_connection

def handler(signum, frame):
    sys.exit(0)

signal.signal(signal.SIGTERM, handler)
with socket.create_server(("127.0.0.1", 0)) as listener:
    host, port = listener.getsockname()
    print(f"listening on {host}:{port}", flush=True)
    backend_socket, _ = listener.accept()
with backend_socket:
    serve_connection(backend_socket)
signal.pause()
"""


def read_message(reader):
    """Read exactly one message, and leave all later bytes in the reader."""
    header = reader.read(5)
    # one type byte, then a length that counts itself and the payload
    (length,) = struct.unpack_from("!i", header, 1)
    return ENCODING.decode(header + reader.read(length - 4))


def test_backend_process_serves_a_connection_from_startup_to_terminate(start_server):
    # Arrange
    port = start_server([sys.executable, "-c", BACKEND_SCRIPT])

    with (
        socket.create_connection(
            ("127.0.0.1", port), timeout=SOCKET_TIMEOUT_SECONDS
        ) as connection,
        connection.makefile("rb") as reader,
    ):
        # Act and assert: each step needs the reply to the step before it
        connection.sendall(
            ENCODING.encode_startup(StartupMessage(196608, (("user", "alice"),)))
        )
        assert read_message(reader) == AuthenticationOk()
        assert read_message(reader) == ReadyForQuery("I")

        connection.sendall(ENCODING.encode(Query("SELECT 1")))
        error = read_message(reader)
        assert isinstance(error, ErrorResponse)
        assert (error.severity, error.code) == ("ERROR", "0A000")
        assert read_message(reader) == ReadyForQuery("I")

        connection.sendall(ENCODING.encode(Terminate()))
        assert reader.read() == b""  # the backend process closed the connection
