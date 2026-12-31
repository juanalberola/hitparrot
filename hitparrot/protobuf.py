"""Descifra los envíos de Firebase Analytics (POST .../a) y los escribe con el mismo
texto 'batch { bundle { ... } }' que usa Android, para que el resto de la app sea común.

El formato no es público. Los números de campo salen de dos proyectos con licencia MIT:
  github.com/lari/firebase-ga4-app-measurement-protobuf
  github.com/michalnovacek96/flashlight
"""
from __future__ import annotations

import gzip
import struct
import zlib
from datetime import datetime

PARAM: dict = {1: "name", 2: "string_value", 3: "int_value", 4: "float_value", 5: "double_value"}
PARAM[6] = ("param", PARAM)                      # parámetros anidados, como items
EVENT = {1: ("param", PARAM), 2: "name", 3: "timestamp_millis", 4: "previous_timestamp_millis"}
USER = {1: "set_timestamp_millis", 2: "name", 3: "string_value", 4: "int_value", 5: "float_value", 6: "double_value"}
BUNDLE = {
    1: "protocol_version", 2: ("event", EVENT), 3: ("user_property", USER), 4: "upload_timestamp_millis",
    5: "start_timestamp_millis", 6: "end_timestamp_millis", 7: "previous_bundle_end_timestamp_millis",
    8: "platform", 9: "os_version", 10: "device_model", 11: "user_default_language", 12: "time_zone_offset_minutes",
    13: "app_store", 14: "app_id", 16: "app_version", 17: "gmp_version", 18: "uploading_gmp_version",
    19: "resettable_device_id", 20: "non_personalized_ads", 21: "app_instance_id", 22: "dev_cert_hash",
    23: "bundle_sequential_index", 25: "gmp_app_id", 26: "previous_bundle_start_timestamp_millis",
    27: "vendor_device_id", 30: "firebase_instance_id", 31: "app_version_major", 35: "config_version",
    46: "dynamite_version", 52: "consent_signals", 71: "consent_diagnostics", 77: "delivery_index",
}
BATCH = {1: ("bundle", BUNDLE)}


class DecodeError(ValueError):
    pass


def _varint(b: bytes, i: int) -> tuple[int, int]:
    value = shift = 0
    while True:
        if i >= len(b) or shift > 63:
            raise DecodeError("varint")
        value |= (b[i] & 0x7F) << shift
        shift += 7
        i += 1
        if not b[i - 1] & 0x80:
            return value, i


def _fields(b: bytes):
    i = 0
    while i < len(b):
        key, i = _varint(b, i)
        num, wire = key >> 3, key & 7
        if wire == 0:
            v, i = _varint(b, i)
            yield num, v - (1 << 64) if v >= 1 << 63 else v
            continue
        if wire == 2:
            size, i = _varint(b, i)
        elif wire in (1, 5):
            size = 8 if wire == 1 else 4
        else:
            raise DecodeError(f"tipo {wire}")
        if num == 0 or i + size > len(b):
            raise DecodeError("longitud")
        raw = b[i:i + size]
        i += size
        yield num, raw if wire == 2 else struct.unpack("<d" if wire == 1 else "<f", raw)[0]


def _write(b: bytes, schema: dict, depth: int, out: list[str]):
    pad = "  " * depth
    for num, value in _fields(b):
        spec = schema.get(num)
        if spec is None:
            continue
        if isinstance(spec, tuple):
            if not isinstance(value, bytes):
                raise DecodeError(spec[0])
            out.append(f"{pad}{spec[0]} {{")
            _write(value, spec[1], depth + 1, out)
            out.append(f"{pad}}}")
            continue
        if isinstance(value, bytes):
            value = value.decode("utf-8", "replace").replace("\r", "").replace("\n", "\\n")
        elif isinstance(value, float):
            value = float(f"{value:.7g}") if spec == "float_value" else value
        out.append(f"{pad}{spec}: {value}")


def unpack(body: bytes) -> bytes:
    try:
        if body[:2] == b"\x1f\x8b":
            return gzip.decompress(body)
        if body[:1] == b"\x78":
            return zlib.decompress(body)
    except (OSError, EOFError, zlib.error):
        pass
    return body


def decode(body: bytes, when: datetime | None = None) -> list[tuple[str, int, list[str]]]:
    """Devuelve [(app, número de eventos, líneas de log)], una entrada por bundle."""
    result = []
    when = when or datetime.now()
    for num, value in _fields(unpack(body)):
        if num != 1 or not isinstance(value, bytes):
            continue
        text: list[str] = []
        _write(value, BUNDLE, 2, text)
        app = next((x.split(": ", 1)[1] for x in text if x.startswith("    app_id: ")), "")
        events = text.count("    event {")
        if not app or not events:
            continue
        head = f"{when:%m-%d %H:%M:%S}.{when.microsecond // 1000:03d}     1     1 V FA-SVC  : "
        lines = [f"Uploading data. app, uncompressed size, data: {app}, {len(value)}, ",
                 "batch {", "  bundle {", *text, "  }", "}"]
        result.append((app, events, [head + x for x in lines]))
    return result
