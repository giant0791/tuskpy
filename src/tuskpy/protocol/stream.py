"""The stream decoder: turns chunks of bytes into protocol messages."""

from collections.abc import Iterator

from tuskpy.protocol.encoding import Message, TuskpyEncoding
from tuskpy.protocol.messages import StartupMessage


class StreamDecoder:
    """The part of the wire encoding that turns chunks of bytes into messages.

    The caller gives the bytes of one connection in chunks of any size. The
    stream decoder never reads a socket. It reads the frontend to backend
    direction.

    .. versionadded:: 0.1.0
    """

    _buffer: bytes
    """The bytes that the caller gave and that are not decoded yet."""

    _encoding: TuskpyEncoding
    """The wire encoding that turns the bytes of one message into a message."""

    def __init__(self) -> None:
        """Make a stream decoder with an empty buffer."""
        self._buffer = b""
        self._encoding = TuskpyEncoding()

    def feed(self, data: bytes) -> None:
        """Add a chunk of bytes to the buffer.

        Args:
            data (bytes): The next chunk of bytes from the connection.
        """
        self._buffer += data

    def get_messages(self) -> Iterator[StartupMessage | Message]:
        """Yield each complete protocol message in the buffer, in wire order.

        Yields:
            StartupMessage | Message: The next complete protocol message.
        """
        yield self._encoding.decode_startup(self._buffer)
