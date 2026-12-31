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
    while data := connection.recv(1024):
        decoder.feed(data)
        for message in decoder.get_messages():
            if isinstance(message, Terminate):
                return
            response_bytes = _handle(message)
            try:
                connection.sendall(response_bytes)
            except BrokenPipeError as err:
                logger.warning(
                    "frontend disconnected before it received the reply: %s", err
                )
                return

    try:
        decoder.end_of_stream()
    except WireEncodingError as err:
        logger.warning("frontend disconnected before the end of a message: %s", err)
