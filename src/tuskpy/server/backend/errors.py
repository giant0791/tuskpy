"""The errors of the backend."""

from tuskpy.server.errors import SqlState


class BackendError(Exception):
    """Base class for all backend errors.

    .. versionadded:: 0.1.0
    """

    error_code: SqlState
    """The PostgreSQL error code the backend reports in
    :class:`tuskpy.protocol.messages.ErrorResponse`."""


class InvalidAuthorizationSpecificationError(BackendError):
    """The frontend does not identify the user correctly.

    For example, the ``user`` parameter of the startup message is missing or empty.

    .. versionadded:: 0.1.0
    """

    error_code = SqlState.INVALID_AUTHORIZATION_SPECIFICATION


class ProtocolViolationError(BackendError):
    """The frontend does not obey the wire protocol.

    For example, it sends a backend message.

    .. versionadded:: 0.1.0
    """

    error_code = SqlState.PROTOCOL_VIOLATION
