"""The stream decoder: turns chunks of bytes into protocol messages."""

import struct
from collections.abc import Iterator

from tuskpy.protocol.encoding import (
    MAX_STARTUP_MESSAGE_LENGTH,
    MIN_STARTUP_MESSAGE_LENGTH,
    TYPE_BYTE_SIZE,
    Message,
    TuskpyEncoding,
    WireEncodingError,
    raise_if_invalid_length,
    unpack_header_from,
)
from tuskpy.protocol.messages import StartupMessage


def _can_unpack(header_format: str, buffer: bytes, start: int) -> bool:
    """True if there are enough bytes in the buffer from start to unpack."""
    return len(buffer) - start >= struct.calcsize(header_format)


class StreamDecoder:
    """The part of the wire encoding that turns chunks of bytes into messages.

    The caller gives the bytes of one connection in chunks of any size. The
    stream decoder never reads a socket. It reads the frontend to backend
    direction.

    Example:
        The backend reads the socket and gives each chunk to the stream
        decoder. When the socket gives ``b""``, the frontend has closed the
        connection, and the backend calls :meth:`end_of_stream`::

            decoder = StreamDecoder()
            while data := sock.recv(4096):
                decoder.feed(data)
                for message in decoder.get_messages():
                    handle(message)
            decoder.end_of_stream()

        The usage rules are in :doc:`the wire protocol page
        </architecture/protocol>`, section "The stream decoder".

    .. versionadded:: 0.1.0
    """

    _buffer: bytes
    """The bytes that the caller gave and that are not decoded yet."""

    _encoding: TuskpyEncoding
    """The wire encoding that turns the bytes of one message into a message."""

    _offset: int
    """The position in the buffer where the next read starts."""

    _stream_ended: bool
    """``True`` after the first call to :meth:`end_of_stream`."""

    def __init__(self) -> None:
        """Make a stream decoder with an empty buffer."""
        self._buffer = b""
        self._offset = 0
        self._stream_ended = False
        self._encoding = TuskpyEncoding()

    def feed(self, data: bytes) -> None:
        """Add a chunk of bytes to the buffer.

        Args:
            data (bytes): The next chunk of bytes from the connection.

        Raises:
            RuntimeError: If the caller already called :meth:`end_of_stream`.
        """
        if self._stream_ended:
            raise RuntimeError("feed() after end_of_stream()")

        self._buffer += data

    def get_messages(self) -> Iterator[StartupMessage | Message]:
        """Yield each complete protocol message in the buffer, in wire order.

        Yields:
            StartupMessage | Message: The next complete protocol message.
        """
        while (message_end := self._find_message_end(self._offset)) is not None:
            message_start = self._offset
            message_bytes = self._buffer[message_start:message_end]
            if message_start == 0:
                # the first message is a startup message
                message = self._encoding.decode_startup(message_bytes)
            else:
                message = self._encoding.decode(message_bytes)
            self._offset = message_end
            yield message

    def end_of_stream(self) -> None:
        """Tell the stream decoder that no more bytes come.

        The method ends the stream, but it does not decode messages.
        Complete messages that the caller did not read stay in the
        buffer. The caller can still read them with :meth:`get_messages`.

        Raises:
            WireEncodingError: If the bytes after the last complete message
                are part of a message.
            RuntimeError: If the caller already called this method.
        """
        if self._stream_ended:
            raise RuntimeError("end_of_stream() after end_of_stream()")

        self._stream_ended = True
        position = self._offset
        while (message_end := self._find_message_end(position)) is not None:
            position = message_end

        bytes_left = len(self._buffer) - position
        if bytes_left > 0:
            raise WireEncodingError(
                f"stream ends inside a message: {bytes_left} bytes left"
            )

    def _find_message_end(self, message_start: int) -> int | None:
        """Find the end of the message that starts at message_start.

        Args:
            message_start (int): The position of the first byte of the message.

        Raises:
            WireEncodingError: If the header of the message is not valid.

        Returns:
            int | None: The position after the last byte of the message, or
            None if the buffer does not hold the complete message.
        """
        if message_start == 0:
            # the startup message has no type byte
            if not _can_unpack("!i", self._buffer, message_start):
                return None
            (length,) = struct.unpack_from("!i", self._buffer, message_start)
            raise_if_invalid_length(
                StartupMessage.__name__,
                length,
                minimum=MIN_STARTUP_MESSAGE_LENGTH,
                maximum=MAX_STARTUP_MESSAGE_LENGTH,
            )
            message_size = int(length)
        else:
            if not _can_unpack("!Bi", self._buffer, message_start):
                return None
            _, length = unpack_header_from(self._buffer, message_start)
            message_size = TYPE_BYTE_SIZE + length

        message_end = message_start + message_size
        if message_end > len(self._buffer):
            return None
        return message_end
