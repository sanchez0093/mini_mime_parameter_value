# mini_mime_parameter_value

Encodes and decodes RFC 2231 continuation segments for non-ASCII parameter
values in `Content-Disposition` headers.

```python
from mini_mime_parameter_value import encode_parameter_value, decode_parameter_value

header = encode_parameter_value("filename", "\u20ac rates.txt")
# 'filename*=UTF-8\'\'%E2%82%AC%20rates.txt'

value = decode_parameter_value(["UTF-8''%E2%82%AC%20rates.txt"])
# '\u20ac rates.txt'
```

When a value is too long for a single segment, the encoder emits numbered
continuation lines:

```python
header = encode_parameter_value("filename", "\u20ac" * 40, segment_length=20)
# 'filename*0*=UTF-8\'\'%E2%82%AC...\nfilename*1*=...'
```

The returned string contains `\n` between segments; callers are responsible
for folding those into the actual header line breaks.

## Why this exists

A `Content-Disposition` header is required to be ASCII, but filenames are
not. RFC 2231 defines an escape hatch: mark the parameter with a trailing
`*`, declare the charset, and percent-encode the UTF-8 bytes. Long values
are split into `name*0*`, `name*1*`, ... segments.

Most Python code reaches for `email.message.Message` or
`email.header.Header` to do this. Those are heavyweight, they fold headers
according to a different set of rules, and they do not expose a clean
round-trip for a single parameter value. This library does one thing: it
takes a name and a value and returns the header fragment, and it can parse
that fragment back.

The trade-off is that only UTF-8 is supported. RFC 2231 allows other
charsets, but no mainstream client emits them for filenames, and
supporting them would mean shipping codec tables we cannot test here.
ASCII-only values are left in the simpler `name=value` or quoted-string
form rather than being forced through the extended syntax.

## The awkward edge

Continuation segments must not split a `%XX` escape across two lines. The
encoder splits on escape boundaries, so a segment may be shorter than the
requested `segment_length` when the next escape would not fit. The decoder
is strict: it rejects unknown charsets, truncated escapes, invalid hex,
and invalid UTF-8 rather than silently producing a replacement character.

## API

- `encode_parameter_value(name, value, segment_length=78)` -> `str`
- `decode_parameter_value(segments)` -> `str`
