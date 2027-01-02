"""The message loop: reads the messages of one connection and answers them."""

import logging
import socket

from tuskpy.protocol import (
    AuthenticationOk,
    ErrorResponse,
    Message,
    Query,
    ReadyForQuery,
    StartupMessage,
    StreamDecoder,
    Terminate,
    TuskpyEncoding,
    WireEncodingError,
)
from tuskpy.server.backend.errors import (
    BackendError,
    InvalidAuthorizationSpecificationError,
    ProtocolViolationError,
)
from tuskpy.server.errors import SqlState

logger = logging.getLogger(__name__)


def _raise_if_user_missing(message: StartupMessage) -> None:
    parameters = dict(message.parameters)
    user = parameters.get("user")
    if user is None or user == "":
        raise InvalidAuthorizationSpecificationError(
            "frontend sent incorrect StartupMessage: "
            f"value for parameter 'user' is missing: {message.parameters}"
        )


def _handle(message: StartupMessage | Message) -> bytes:
    """Construct a reply to the message the frontend sends.

    Raises:
        InvalidAuthorizationSpecificationError: If a ``StartupMessage`` has no user.
        ProtocolViolationError: If the message is one that a frontend must not send.
    """
    encoding = TuskpyEncoding()
    if isinstance(message, StartupMessage):
        _raise_if_user_missing(message)
        response_bytes = b"".join(
            [
                encoding.encode(AuthenticationOk()),
                encoding.encode(ReadyForQuery("I")),
            ]
        )
    elif isinstance(message, Query):
        response_bytes = b"".join(
            [
                encoding.encode(
                    ErrorResponse(
                        localized_severity="ERROR",
                        severity="ERROR",
                        code=SqlState.FEATURE_NOT_SUPPORTED,
                        message="SQL statements are not supported yet",
                    )
                ),
                encoding.encode(ReadyForQuery("I")),
            ]
        )
    else:
        raise ProtocolViolationError(
            f"frontend sent backend message: {type(message).__name__}"
        )

    return response_bytes


def _send_fatal_error(
    connection: socket.socket, error_code: SqlState, error_text: str
) -> None:
    encoding = TuskpyEncoding()
    response = ErrorResponse(
        localized_severity="FATAL",
        severity="FATAL",
        code=error_code,
        message=error_text,
    )
    try:
        connection.sendall(encoding.encode(response))
    except BrokenPipeError, ConnectionResetError:
        logger.warning(
            "frontend disconnected before it received the fatal ErrorResponse: %s",
            error_text,
        )


def serve_connection(connection: socket.socket) -> None:
    """Provide the backend loop to serve a connection initiated by the frontend."""
    decoder = StreamDecoder()
    try:
        while data := connection.recv(1024):
            decoder.feed(data)
            for message in decoder.get_messages():
                if isinstance(message, Terminate):
                    return
                response_bytes = _handle(message)
                connection.sendall(response_bytes)

    except BackendError as err:
        _send_fatal_error(
            connection,
            error_code=err.error_code,
            error_text=str(err),
        )
        return

    except WireEncodingError as err:
        # after bad bytes, the stream decoder cannot find the start of the next message
        _send_fatal_error(
            connection, error_code=SqlState.PROTOCOL_VIOLATION, error_text=str(err)
        )
        return

    except ConnectionResetError as err:
        logger.warning("frontend disconnected before it read all replies: %s", err)
        return

    except BrokenPipeError as err:
        logger.warning("frontend disconnected before it received the reply: %s", err)
        return

    try:
        decoder.end_of_stream()
    except WireEncodingError as err:
        logger.warning("frontend disconnected before the end of a message: %s", err)
