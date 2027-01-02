"""The errors of the backend."""


class BackendError(Exception):
    """Base class for all backend errors.

    .. versionadded:: 0.1.0
    """


class WrongStartupMessageError(BackendError):
    """The startup message the frontend sends is incorrect.

    For example, the user parameter is missing or empty.

    .. versionadded:: 0.1.0
    """
