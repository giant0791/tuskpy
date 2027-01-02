"""PostgreSQL error codes.

All messages emitted by the PostgreSQL server are assigned five-character error codes
that follow the SQL standard's conventions for “SQLSTATE” codes.
Applications that need to know which error condition has occurred should usually
test the error code, rather than looking at the textual error message.
"""

from enum import StrEnum


class SqlState(StrEnum):
    """Provide the five-character error codes the server emits.

    .. versionadded:: 0.1.0
    """

    INVALID_AUTHORIZATION_SPECIFICATION = "28000"
    PROTOCOL_VIOLATION = "08P01"
    FEATURE_NOT_SUPPORTED = "0A000"
