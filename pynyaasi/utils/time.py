"""Convert the sites' Unix upload times to local, timezone-aware datetimes."""

import datetime

from tzlocal import get_localzone


def unix_timestamp_to_datetime(unix_timestamp: float) -> datetime.datetime:
    """
    Convert Unix seconds to an aware datetime in the host's local time zone.

    Start from the UTC instant so the local offset and any daylight saving transition
    correspond to the time of the upload.

    :param unix_timestamp: Seconds since the Unix epoch, including any fractional part.
    :type unix_timestamp: int or float
    :return: The same instant in the time zone returned by :func:`tzlocal.get_localzone`.
    :rtype: datetime.datetime
    :raises TypeError: If the timestamp is not a number.
    :raises ValueError: If the timestamp is NaN or gives an invalid date.
    :raises OverflowError: If the timestamp is outside the supported range.
    :raises OSError: If the platform cannot convert the timestamp.
    :raises KeyError: If the configured local time zone is unknown.

    Example::

        >>> from pynyaasi.utils import unix_timestamp_to_datetime
        >>> uploaded = unix_timestamp_to_datetime(1676778484.125)
        >>> uploaded.utcoffset() is not None
        True
        >>> uploaded.timestamp()
        1676778484.125
    """
    utc_datetime = datetime.datetime.fromtimestamp(unix_timestamp, datetime.timezone.utc)
    return utc_datetime.astimezone(get_localzone())
