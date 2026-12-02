"""The errors of the wire protocol."""


class WireEncodingError(Exception):
    """A wire encoding cannot turn a protocol message into bytes, or back."""
