"""Backend: the message loop that serves one connection."""

import socket

from tuskpy.protocol import (
    AuthenticationOk,
    ReadyForQuery,
    StartupMessage,
    StreamDecoder,
    TuskpyEncoding,
)


def serve_connection(connection: socket.socket) -> None:
    """Provide the backend loop to serve a connection initiated by the frontend."""
    decoder = StreamDecoder()
    encoding = TuskpyEncoding()
    while data := connection.recv(1024):
        decoder.feed(data)
        for message in decoder.get_messages():
            if isinstance(message, StartupMessage):
                response_bytes = encoding.encode(AuthenticationOk()) + encoding.encode(
                    ReadyForQuery("I")
                )
                connection.sendall(response_bytes)
    decoder.end_of_stream()
