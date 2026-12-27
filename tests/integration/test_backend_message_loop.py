import socket

from tuskpy.protocol import (
    AuthenticationOk,
    ReadyForQuery,
    StartupMessage,
    TuskpyEncoding,
)
from tuskpy.server.backend import serve_connection

SOCKET_TIMEOUT_SECONDS = 2


def test_backend_answers_a_startup_message_and_is_ready_for_a_query():
    # Arrange
    encoding = TuskpyEncoding()
    startup_message = StartupMessage(196608, (("user", "alice"),))
    frontend_socket, backend_socket = socket.socketpair()
    with frontend_socket, backend_socket:
        frontend_socket.settimeout(SOCKET_TIMEOUT_SECONDS)
        backend_socket.settimeout(SOCKET_TIMEOUT_SECONDS)
        frontend_socket.sendall(encoding.encode_startup(startup_message))
        frontend_socket.shutdown(socket.SHUT_WR)

        # Act
        serve_connection(backend_socket)
        backend_socket.close()
        with frontend_socket.makefile("rb") as reader:
            replies = reader.read()

    # Assert
    assert replies == (
        encoding.encode(AuthenticationOk()) + encoding.encode(ReadyForQuery("I"))
    )
