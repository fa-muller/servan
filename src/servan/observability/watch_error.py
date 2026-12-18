"""The error of the watch daemon and its adapters."""
from __future__ import annotations

from ..errors import ServanError


class WatchError(ServanError):
    """The OpenCode server is unreachable or answered in an unexpected shape."""
    exit_code = 2
