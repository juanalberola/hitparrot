import gzip
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from hitparrot.ios import clean_host, host_rules  # noqa: E402
from hitparrot.parser import Session, parse_line, plain  # noqa: E402
from hitparrot.protobuf import DecodeError, decode  # noqa: E402

APP = "com.tienda.ios"


# Codificador mínimo, solo para las pruebas
def vi(n):
    n &= (1 << 64) - 1
    out = b""
    while True:
        out += bytes([n & 127 | (128 if n > 127 else 0)])
        n >>= 7
        if not n:
            return out


def f(num, v):
    if isinstance(v, int):
        return vi(num << 3) + vi(v)
    if isinstance(v, float):
        return vi(num << 3 | 1) + struct.pack("<d", v)
    v = v.encode() if isinstance(v, str) else v
    return vi(num << 3 | 2) + vi(len(v)) + v


def param(k, v):
    if isinstance(v, list):
        return f(1, k) + b"".join(f(6, b"".join(f(6, param(a, b)) for a, b in it.items())) for it in v)
    return f(1, k) + f({str: 2, int: 3, float: 5}[type(v)], v)


def body(events, props=(), app=APP, index=1):
    b = f(1, 1)
    for name, ms, params in events:
        b += f(2, b"".join(f(1, param(k, v)) for k, v in params.items()) + f(2, name) + f(3, ms))
    for k, v in dict(props).items():
        b += f(3, f(1, 1798725400000) + f(2, k) + f(3 if isinstance(v, str) else 4, v))
    b += f(8, "ios") + f(14, app) + f(16, "3.1.0") + f(23, index) + f(52, "G111") + f(99, "campo desconocido")
    return gzip.compress(f(1, b))


ITEMS = [{"item_id": "A1", "item_name": "Zapatilla, negra", "price": 89.95, "quantity": 1},
         {"item_id": "B2", "price": 12.5, "quantity": -2}]
SHOP = [("_vs", 1798725420000, {"_o": "auto", "_sn": "Home"}),
        ("purchase", 1798725430000, {"_o": "app", "transaction_id": "T-1", "value": 114.95, "currency": "EUR",
                                     "nota": "línea 1\nlínea 2", "items": ITEMS})]


def session(*bodies, app=APP):
    s = Session(app)
    for b in bodies:
        for _, _, lines in decode(b):
            for raw in lines:
                s.feed(parse_line(raw))
    return s


def test_upload_becomes_events():
    s = session(body(SHOP, {"_id": "u-77", "plan": "premium", "_fot": 1798000000000}))
    view, buy = s.events
    assert view.name == "screen_view" and view.auto and view.origin == "auto"
    assert buy.items == ITEMS and buy.params["value"].type == "double" and buy.warnings() == []
    assert buy.params["nota"].value == "línea 1\\nlínea 2"
    assert buy.user_props["user_id"].value == "u-77" and not buy.user_props["user_id"].auto
    assert buy.user_props["plan"].value == "premium" and buy.user_props["first_open_time"].auto
    assert buy.bundle["consent_signals"] == "G111" and buy.uploaded


def test_retry_other_app_and_garbage():
    assert len(session(body(SHOP), body(SHOP)).events) == 2
    assert session(body(SHOP, app="com.otra")).events == []
    assert [x[:2] for x in decode(body(SHOP))] == [(APP, 2)]
    for bad in (b"", b"hola mundo esto no es protobuf", b"\x1f\x8bxx"):
        try:
            assert decode(bad) == []
        except DecodeError:
            pass


def test_hosts():
    import re
    ok = lambda h: any(re.search(r, h) for r in host_rules(["sgtm.miweb.com"]))
    assert ok("app-measurement.com:443") and ok("region1.app-measurement.com:443") and ok("sgtm.miweb.com:443")
    assert not ok("miapp-measurement.com.malo.es:443") and not ok("otraapp-measurement.com:443") and not ok("banco.es:443")
    assert clean_host("https://sgtm.miweb.com/x") == "sgtm.miweb.com" and clean_host("no válido") is None


if __name__ == "__main__":
    for n, t in list(globals().items()):
        if n.startswith("test_"):
            t(); print("ok", n)
