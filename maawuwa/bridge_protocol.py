"""Framed, lossless BGR transport over the private WSL interop pipes."""

import json
import struct


HEADER = struct.Struct('<II')
MAX_METADATA = 8192
MAX_FRAME = 3840 * 2160 * 3


def read_packet(stream):
    header = stream.read(HEADER.size)
    if not header:
        raise EOFError('Windows bridge disconnected')
    if len(header) != HEADER.size:
        raise EOFError('Incomplete Windows bridge header')
    length, pixels = HEADER.unpack(header)
    if not 0 < length <= MAX_METADATA or pixels > MAX_FRAME:
        raise ValueError('Invalid Windows bridge packet size')
    metadata = stream.read(length)
    if len(metadata) != length:
        raise EOFError('Incomplete Windows bridge metadata')
    payload = stream.read(pixels)
    if len(payload) != pixels:
        raise EOFError('Incomplete Windows bridge frame')
    data = json.loads(metadata)
    if not isinstance(data, dict):
        raise ValueError('Invalid Windows bridge metadata')
    return data, payload


def write_packet(stream, data, payload=b''):
    metadata = json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode()
    if not 0 < len(metadata) <= MAX_METADATA or len(payload) > MAX_FRAME:
        raise ValueError('Invalid Windows bridge packet size')
    stream.write(HEADER.pack(len(metadata), len(payload)))
    stream.write(metadata)
    if len(payload):
        stream.write(payload)
    stream.flush()
