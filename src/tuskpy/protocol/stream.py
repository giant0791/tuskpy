"""The stream decoder: turns chunks of bytes into protocol messages."""

import struct
from collections.abc import Iterator

from tuskpy.protocol.encoding import (
    LENGTH_FIELD_SIZE,
    TYPE_BYTE_SIZE,
    Message,
    TuskpyEncoding,
)
from tuskpy.protocol.errors import WireEncodingError
from tuskpy.protocol.messages import StartupMessage


def _can_unpack(header_format: str, buffer: bytes, start: int) -> bool:
    """True if there are enough bytes in the buffer from start to unpack."""
    return len(buffer) - start >= struct.calcsize(header_format)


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

    _offset: int
    """The position in the buffer where the next read starts."""

    def __init__(self) -> None:
        """Make a stream decoder with an empty buffer."""
        self._buffer = b""
        self._offset = 0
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
        buffer_size = len(self._buffer)
        if self._offset == buffer_size:
            return

        message_start = self._offset
        if self._offset == 0:
            # the buffer is unread, the first message is a startup message
            if not _can_unpack("!i", self._buffer, message_start):
                # not enough bytes to unpack the message size
                return

            (message_size,) = struct.unpack_from("!i", self._buffer, message_start)
            message_end = message_start + message_size
            if message_end > buffer_size:
                # the buffer does not contain a complete message: nothing to yield
                return

            message = self._encoding.decode_startup(
                self._buffer[message_start:message_end]
            )
            self._offset = message_end
            yield message

        while self._offset < buffer_size:
            # buffer is not completely read: decode the next message
            message_start = self._offset
            if not _can_unpack("!Bi", self._buffer, message_start):
                # not enough bytes to unpack the message header
                return

            _, length = struct.unpack_from("!Bi", self._buffer, message_start)
            if length < LENGTH_FIELD_SIZE:
                raise WireEncodingError(
                    f"message length is below {LENGTH_FIELD_SIZE}: {length}"
                )

            message_size = TYPE_BYTE_SIZE + length
            message_end = message_start + message_size
            if message_end > buffer_size:
                # the buffer does not contain a complete message: nothing to yield
                return

            message = self._encoding.decode(self._buffer[message_start:message_end])
            self._offset = message_end
            yield message
