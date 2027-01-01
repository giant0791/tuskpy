"""Backend: the message loop that serves one connection."""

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

logger = logging.getLogger(__name__)


def _handle(message: StartupMessage | Message) -> bytes:
    """Construct a reply to the message the frontend sends."""
    encoding = TuskpyEncoding()
    response_bytes = b""
    if isinstance(message, StartupMessage):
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
                        code="0A000",
                        message="SQL statements are not supported yet",
                    )
                ),
                encoding.encode(ReadyForQuery("I")),
            ]
        )

    return response_bytes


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

    except WireEncodingError as err:
        # after bad bytes, the stream decoder cannot find the start of the next message
        encoding = TuskpyEncoding()
        response = ErrorResponse(
            localized_severity="FATAL", severity="FATAL", code="08P01", message=str(err)
        )
        try:
            connection.sendall(encoding.encode(response))
        except BrokenPipeError, ConnectionResetError:
            logger.warning(
                "frontend disconnected before it received the fatal ErrorResponse: %s",
                err,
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
