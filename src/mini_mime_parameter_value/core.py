"""RFC 2231 parameter value encoding for Content-Disposition headers.

This module implements the continuation-segment form of RFC 2231 for
parameter values that contain non-ASCII characters. The canonical form
is::

    filename*=UTF-8''%E2%82%AC%20rates.txt

For values that are too long for a single line, the encoder emits
continuation segments::

    filename*0*=UTF-8''%E2%82%AC%20rates
    filename*1*=.txt

Only the UTF-8 charset is emitted; RFC 2231 mandates that receivers
support UTF-8, and the trade-off here is that we do not try to negotiate
or detect other charsets. The decoder likewise only accepts UTF-8.
"""

from __future__ import annotations

from typing import Iterable

# RFC 2231 says a parameter value may be split into continuation segments.
# The ABNF does not give a hard maximum, but real-world header parsers
# (and the original RFC 2231 examples) keep individual segments short.
# 78 is the classic RFC 5322 recommended line length minus a little room
# for the parameter name and the ``*0*=`` prefix.
DEFAULT_SEGMENT_LENGTH = 78

_UNRESERVED = frozenset(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_.!~*'()"
)


def _is_ascii(value: str) -> bool:
    return all(ord(ch) < 128 for ch in value)


def _encode_rfc2231(value: str) -> str:
    """Percent-encode *value* using the RFC 2231 attribute-char rules.

    Only unreserved characters survive unescaped. Everything else,
    including spaces and all non-ASCII code points, becomes ``%XX`` over
    the UTF-8 bytes. This is deliberately conservative: RFC 2231 allows a
    few more characters to pass through, but escaping them too is always
    valid and avoids disagreements between receivers about which
    punctuation is permitted.
    """
    out: list[str] = []
    for byte in value.encode("utf-8"):
        ch = chr(byte)
        if ch in _UNRESERVED:
            out.append(ch)
        else:
            out.append("%{:02X}".format(byte))
    return "".join(out)


def _split_segments(payload: str, length: int) -> list[str]:
    """Split *payload* into chunks of at most *length* characters.

    The split happens on percent-escape boundaries so that a ``%XX``
    triplet is never broken across two segments. If a single escape is
    longer than *length* (only possible for very small lengths), it is
    emitted whole in its own segment rather than truncated.
    """
    if length < 1:
        raise ValueError("segment length must be at least 1")
    segments: list[str] = []
    current: list[str] = []
    current_len = 0
    i = 0
    while i < len(payload):
        if payload[i] == "%":
            token = payload[i : i + 3]
            i += 3
        else:
            token = payload[i]
            i += 1
        if current_len + len(token) > length and current:
            segments.append("".join(current))
            current = []
            current_len = 0
        current.append(token)
        current_len += len(token)
    if current:
        segments.append("".join(current))
    return segments


def encode_parameter_value(
    name: str,
    value: str,
    segment_length: int = DEFAULT_SEGMENT_LENGTH,
) -> str:
    """Encode a single header parameter as one or more RFC 2231 segments.

    *name* is the parameter name (for example ``"filename"``). *value* is
    the raw, unencoded value. The return value is a complete header
    fragment, newline-separated when continuation segments are needed.

    An ASCII-only value is returned in the simple ``name=value`` form with
    quoting applied when the value contains characters that would
    otherwise be illegal in a token. A non-ASCII value (or one that cannot
    be represented as a quoted string safely) is returned in the
    ``name*=UTF-8''...`` form, split into ``name*0*``, ``name*1*``, ...
    when it exceeds *segment_length* characters.
    """
    if not name:
        raise ValueError("parameter name must not be empty")
    if segment_length < 1:
        raise ValueError("segment length must be at least 1")

    if _is_ascii(value) and _is_token_safe(value):
        return "{}={}".format(name, value)

    if _is_ascii(value):
        # ASCII but not token-safe: a quoted-string is the simplest legal
        # representation and is universally understood.
        return '{}={}'.format(name, _quote(value))

    encoded = _encode_rfc2231(value)
    prefix = "UTF-8''"
    payload = prefix + encoded

    # Continuation is needed when the whole extended value would not fit
    # in one segment. We always emit at least one segment.
    if len(payload) <= segment_length:
        return "{}*={}".format(name, payload)

    # The first segment carries the ``name*0*=`` form; subsequent ones use
    # ``name*N*=``. The charset and language prefix go on segment 0 only.
    body = encoded
    chunks = _split_segments(body, max(1, segment_length - len(prefix)))
    lines = ["{}*0*={}{}".format(name, prefix, chunks[0])]
    for index, chunk in enumerate(chunks[1:], start=1):
        lines.append("{}*{}*={}".format(name, index, chunk))
    return "\n".join(lines)


def _is_token_safe(value: str) -> bool:
    """Return True when *value* can appear as an unquoted token."""
    if not value:
        return False
    return all(ch in _UNRESERVED for ch in value)


def _quote(value: str) -> str:
    """Escape a value for use inside a quoted-string.

    RFC 2231's quoted-string rules are the same as RFC 822's: backslash
    and double-quote must be escaped, and control characters are not
    allowed at all. We reject control characters rather than trying to
    fold them, because a parameter value with an embedded newline is far
    more likely to be an injection attempt than a legitimate filename.
    """
    for ch in value:
        if ord(ch) < 0x20 or ord(ch) == 0x7F:
            raise ValueError("control characters are not allowed in parameter values")
    return '"{}"'.format(value.replace("\\", "\\\\").replace('"', '\\"'))


def decode_parameter_value(segments: Iterable[str]) -> str:
    """Decode RFC 2231 continuation segments back into a single value.

    *segments* is an iterable of strings as they appear after the ``=``
    in the header, for example ``["UTF-8''%E2%82%AC", ".txt"]`` for the
    header lines ``filename*0*=UTF-8''%E2%82%AC`` and
    ``filename*1*=.txt``. The first segment may carry the ``charset''``
    prefix; later segments must not. The function is strict: it raises
    :class:`ValueError` on unknown charsets, malformed percent escapes, or
    a segment list that is empty.

    Only UTF-8 is accepted, matching the encoder. This is a deliberate
    simplification: RFC 2231 permits other charsets, but no mainstream
    client emits them for filenames and accepting them would require
    codec detection that we cannot test without third-party data.
    """
    parts = list(segments)
    if not parts:
        raise ValueError("at least one segment is required")

    first = parts[0]
    if first.startswith("*"):
        first = first[1:]
    charset, sep, remainder = first.partition("''")
    if not sep:
        # No charset prefix: treat the whole thing as encoded bytes in the
        # default charset, which for this library is UTF-8.
        charset = "UTF-8"
        remainder = first
    if charset.upper() not in ("UTF-8", "UTF8"):
        raise ValueError("unsupported charset: {!r}".format(charset))

    encoded = remainder + "".join(parts[1:])
    return _percent_decode(encoded)


def _percent_decode(value: str) -> str:
    out = bytearray()
    i = 0
    length = len(value)
    while i < length:
        ch = value[i]
        if ch == "%":
            if i + 2 >= length:
                raise ValueError("truncated percent escape in {!r}".format(value))
            hex_digits = value[i + 1 : i + 3]
            try:
                out.append(int(hex_digits, 16))
            except ValueError:
                raise ValueError(
                    "invalid percent escape %{} in {!r}".format(hex_digits, value)
                ) from None
            i += 3
        else:
            if ord(ch) > 127:
                raise ValueError(
                    "unexpected non-ASCII character {!r} in encoded value".format(ch)
                )
            out.append(ord(ch))
            i += 1
    try:
        return out.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("invalid UTF-8 in encoded value") from exc
