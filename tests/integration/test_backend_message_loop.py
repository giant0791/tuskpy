import select
import socket
import struct

import pytest

from tuskpy.protocol import (
    AuthenticationOk,
    CommandComplete,
    DataRow,
    ErrorResponse,
    Query,
    ReadyForQuery,
    RowDescription,
    StartupMessage,
    Terminate,
    TuskpyEncoding,
)
from tuskpy.server.backend import serve_connection

SOCKET_TIMEOUT_SECONDS = 2
ENCODING = TuskpyEncoding()
STARTUP_BYTES = ENCODING.encode_startup(
    StartupMessage(196608, (("user", "alice"),)),
)


def get_replies(frontend_bytes, *, frontend_stays_open=False):
    """Serve one connection and return the messages that the backend sends.

    With frontend_stays_open, a backend that waits for more bytes raises a
    TimeoutError.
    """
    frontend_socket, backend_socket = socket.socketpair()
    with frontend_socket, backend_socket:
        frontend_socket.settimeout(SOCKET_TIMEOUT_SECONDS)
        backend_socket.settimeout(SOCKET_TIMEOUT_SECONDS)
        frontend_socket.sendall(frontend_bytes)
        if not frontend_stays_open:
            frontend_socket.shutdown(socket.SHUT_WR)
        serve_connection(backend_socket)
        backend_socket.close()
        with frontend_socket.makefile("rb") as reader:
            reply_bytes = reader.read()

    replies = []
    while reply_bytes:
        # one type byte, then a length that counts itself and the payload
        (length,) = struct.unpack_from("!i", reply_bytes, 1)
        replies.append(ENCODING.decode(reply_bytes[: 1 + length]))
        reply_bytes = reply_bytes[1 + length :]
    return replies


def test_backend_answers_a_startup_message_and_is_ready_for_a_query():
    replies = get_replies(STARTUP_BYTES)

    assert replies == [AuthenticationOk(), ReadyForQuery("I")]


def test_backend_rejects_a_query_and_is_ready_for_the_next_query():
    # Arrange
    query_bytes = ENCODING.encode(Query("SELECT 1"))

    # Act
    replies = get_replies(STARTUP_BYTES + query_bytes)

    # Assert
    query_replies = replies[2:]
    assert [type(reply) for reply in query_replies] == [ErrorResponse, ReadyForQuery]
    error, ready = query_replies
    assert (error.severity, error.code) == ("ERROR", "0A000")
    assert ready == ReadyForQuery("I")


def test_backend_answers_a_second_query_after_an_error_response():
    # Arrange
    first_query = ENCODING.encode(Query("SELECT 1"))
    second_query = ENCODING.encode(Query("SELECT 2"))

    # Act
    replies = get_replies(STARTUP_BYTES + first_query + second_query)

    # Assert
    query_replies = replies[2:]
    assert [type(reply) for reply in query_replies] == [
        ErrorResponse,
        ReadyForQuery,
        ErrorResponse,
        ReadyForQuery,
    ]


def test_backend_stops_after_a_terminate_while_the_frontend_socket_is_open():
    # Arrange
    startup_replies = ENCODING.encode(AuthenticationOk()) + ENCODING.encode(
        ReadyForQuery("I")
    )
    frontend_socket, backend_socket = socket.socketpair()
    with frontend_socket, backend_socket:
        frontend_socket.settimeout(SOCKET_TIMEOUT_SECONDS)
        backend_socket.settimeout(SOCKET_TIMEOUT_SECONDS)
        frontend_socket.sendall(STARTUP_BYTES + ENCODING.encode(Terminate()))

        # Act: a backend that waits for more bytes raises a TimeoutError here
        serve_connection(backend_socket)

        # Assert
        backend_socket.close()
        with frontend_socket.makefile("rb") as reader:
            assert reader.read() == startup_replies


def test_backend_logs_a_startup_message_that_is_cut_short_and_stops(caplog):
    # Arrange
    caplog.set_level("DEBUG")  # the test accepts each log level
    cut_startup_bytes = STARTUP_BYTES[:-1]

    # Act: the frontend disconnects before it sends the last byte
    replies = get_replies(cut_startup_bytes)

    # Assert
    assert replies == []
    assert "stream ends inside a message" in caplog.text


def test_backend_stops_when_the_frontend_closes_its_socket_before_the_reply(caplog):
    # Arrange
    caplog.set_level("DEBUG")  # the test accepts each log level
    # a backend that does not stop finds the cut Query and logs a second time
    cut_query_bytes = ENCODING.encode(Query("SELECT 1"))[:-1]
    frontend_socket, backend_socket = socket.socketpair()
    with frontend_socket, backend_socket:
        backend_socket.settimeout(SOCKET_TIMEOUT_SECONDS)
        frontend_socket.sendall(STARTUP_BYTES + cut_query_bytes)
        frontend_socket.close()

        # Act: an error that leaves serve_connection fails the test here
        serve_connection(backend_socket)

    # Assert
    assert len(caplog.messages) == 1
    assert "frontend disconnected" in caplog.text


def test_backend_stops_when_the_frontend_closes_its_socket_with_an_unread_reply(caplog):
    # Arrange
    caplog.set_level("DEBUG")  # the test accepts each log level
    frontend_socket, backend_socket = socket.socketpair()
    with frontend_socket, backend_socket:
        backend_socket.settimeout(SOCKET_TIMEOUT_SECONDS)
        # the test sends the reply itself, so that it is unread at the close
        backend_socket.sendall(ENCODING.encode(ReadyForQuery("I")))
        frontend_socket.sendall(STARTUP_BYTES[:-1])
        frontend_socket.close()

        # Act: an error that leaves serve_connection fails the test here
        serve_connection(backend_socket)

    # Assert
    assert len(caplog.messages) == 1
    assert "frontend disconnected" in caplog.text


def test_backend_answers_undecodable_bytes_with_a_fatal_error_and_stops(caplog):
    # Arrange
    caplog.set_level("DEBUG")  # the test accepts each log level
    # "!" is not the type byte of a message, but the length is valid
    bad_bytes = struct.pack("!ci", b"!", 4)

    # Act
    replies = get_replies(STARTUP_BYTES + bad_bytes, frontend_stays_open=True)

    # Assert
    assert replies[:2] == [AuthenticationOk(), ReadyForQuery("I")]
    assert [type(reply) for reply in replies[2:]] == [ErrorResponse]
    error = replies[2]
    assert (error.severity, error.code) == ("FATAL", "08P01")
    assert "unknown message type" in error.message
    assert "frontend disconnected" not in caplog.text


@pytest.mark.parametrize(
    "backend_message",
    [
        pytest.param(AuthenticationOk(), id="AuthenticationOk"),
        pytest.param(ReadyForQuery("I"), id="ReadyForQuery"),
        pytest.param(RowDescription(()), id="RowDescription"),
        pytest.param(DataRow((b"1",)), id="DataRow"),
        pytest.param(CommandComplete("SELECT 1"), id="CommandComplete"),
        pytest.param(
            ErrorResponse("ERROR", "ERROR", "42601", "syntax error"),
            id="ErrorResponse",
        ),
    ],
)
def test_backend_answers_a_backend_message_with_a_fatal_error_and_stops(
    backend_message,
):
    # Arrange: the bytes are correct, but a frontend never sends this message
    message_bytes = ENCODING.encode(backend_message)

    # Act: a backend that waits for more bytes raises a TimeoutError here
    replies = get_replies(STARTUP_BYTES + message_bytes, frontend_stays_open=True)

    # Assert
    assert replies[:2] == [AuthenticationOk(), ReadyForQuery("I")]
    assert [type(reply) for reply in replies[2:]] == [ErrorResponse]
    error = replies[2]
    assert (error.severity, error.code) == ("FATAL", "08P01")
    assert type(backend_message).__name__ in error.message


@pytest.mark.parametrize(
    "parameters",
    [
        pytest.param((("database", "sales"),), id="missing user"),
        pytest.param((("user", ""),), id="empty user"),
    ],
)
def test_backend_answers_a_startup_message_without_a_user_with_a_fatal_error_and_stops(
    parameters, caplog
):
    # Arrange: the bytes are correct, but the backend needs a user name
    caplog.set_level("DEBUG")  # the test accepts each log level
    startup_bytes = ENCODING.encode_startup(StartupMessage(196608, parameters))
    # a backend that does not stop at once finds the cut Query and logs a disconnect
    cut_query_bytes = ENCODING.encode(Query("SELECT 1"))[:-1]

    # Act: a backend that waits for more bytes raises a TimeoutError here
    replies = get_replies(startup_bytes + cut_query_bytes, frontend_stays_open=True)

    # Assert: no AuthenticationOk and no ReadyForQuery
    assert [type(reply) for reply in replies] == [ErrorResponse]
    error = replies[0]
    assert (error.severity, error.code) == ("FATAL", "28000")
    assert "user" in error.message
    assert "frontend disconnected" not in caplog.text


def test_backend_accepts_a_startup_message_with_a_user_and_an_empty_database():
    # Arrange: only the user is mandatory
    parameters = (("user", "alice"), ("database", ""))
    startup_bytes = ENCODING.encode_startup(StartupMessage(196608, parameters))

    # Act
    replies = get_replies(startup_bytes)

    # Assert
    assert replies == [AuthenticationOk(), ReadyForQuery("I")]


def test_backend_stops_when_the_frontend_closes_its_socket_before_a_fatal_error(caplog):
    # Arrange
    caplog.set_level("DEBUG")  # the test accepts each log level
    # a StartupMessage length counts itself and the version, so 3 is too short
    bad_startup_bytes = struct.pack("!i", 3)
    frontend_socket, backend_socket = socket.socketpair()
    with frontend_socket, backend_socket:
        backend_socket.settimeout(SOCKET_TIMEOUT_SECONDS)
        frontend_socket.sendall(bad_startup_bytes)
        frontend_socket.close()

        # Act: an error that leaves serve_connection fails the test here
        serve_connection(backend_socket)

    # Assert
    assert len(caplog.messages) == 1
    assert "frontend disconnected" in caplog.text


def test_backend_stops_when_the_frontend_resets_tcp_before_a_fatal_error(caplog):
    # Arrange
    caplog.set_level("DEBUG")  # the test accepts each log level
    # a StartupMessage length counts itself and the version, so 3 is too short
    bad_startup_bytes = struct.pack("!i", 3)
    # only TCP gives a reset here: a socket pair gives a broken pipe
    with socket.create_server(("127.0.0.1", 0)) as listener:
        frontend_socket = socket.create_connection(
            listener.getsockname(), timeout=SOCKET_TIMEOUT_SECONDS
        )
        backend_socket, _ = listener.accept()
    with frontend_socket, backend_socket:
        backend_socket.settimeout(SOCKET_TIMEOUT_SECONDS)
        backend_socket.sendall(b"unread reply")
        frontend_socket.recv(1, socket.MSG_PEEK)  # wait for the reply, do not read it
        frontend_socket.sendall(bad_startup_bytes)
        frontend_socket.close()
        # wait until the reset is at the backend socket
        poller = select.poll()
        poller.register(backend_socket, select.POLLERR)
        assert poller.poll(SOCKET_TIMEOUT_SECONDS * 1000)

        # Act: an error that leaves serve_connection fails the test here
        serve_connection(backend_socket)

    # Assert
    assert len(caplog.messages) == 1
    assert "frontend disconnected" in caplog.text
