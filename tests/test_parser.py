import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from hitparrot.parser import Session, parse_bundle, parse_line, plain  # noqa: E402

PKG = "com.tienda.demo"


def run(lines, package=PKG, procs=None, **kw):
    s = Session(package, **kw)
    procs = procs if procs is not None else {8120: PKG, 2368: "com.google.android.gms"}
    for raw in lines:
        if l := parse_line(raw):
            s.feed(l, procs.get(l.pid))
    s.flush()
    return s


def sample():
    return (ROOT / "samples/ejemplo.log").read_text(encoding="utf-8").splitlines()


def test_sample_merges_duplicates():
    for s in (run(sample()), run(sample(), None, {})):
        assert [e.name for e in s.events] == [
            "session_start", "screen_view", "login", "view_item_list", "view_item", "add_to_cart", "add_to_cart",
            "seleccionar_filtro", "begin_checkout", "add_payment_info", "purchase", "user_engagement"]
        buy = s.events[10]
        assert buy.uploaded and buy.params["value"].value == 114.95 and buy.params["value"].type == "double"
        assert buy.items[0]["item_name"] == "Zapatilla Trail, negra" and buy.items[1]["quantity"] == 2
        assert buy.user_props["tipo_cliente"].value == "premium" and buy.warnings() == []
        assert s.events[6].warnings() == ["Hay value pero falta currency."]
        assert "tipo_cliente" not in s.events[1].user_props
        assert s.events[7].params["filtro"].value == "talla, color"
        assert s.events[7].params["detalle"].value == '{"talla":[42,43]}'
        assert not s.events[11].uploaded


def test_bundle_nested_and_awkward_values():
    p, cut = parse_bundle('Bundle[{a=x, y, z, j=[{"k":1}], items=[Bundle[{item_name=A}] b, price=1}], Bundle[{item_id=2}]], '
                          'u=https://x.es/?a=1&b=2, vacio=, value=3.5}]')
    assert not cut
    assert plain(p) == {"a": "x, y, z", "j": '[{"k":1}]', "items": [{"item_name": "A}] b", "price": "1"}, {"item_id": "2"}],
                        "u": "https://x.es/?a=1&b=2", "vacio": "", "value": "3.5"}


def test_truncated_line_keeps_what_there_is():
    s = run(["12-31 10:00:00.000  8120  8150 I FA      : Logging event (FE): purchase, Bundle[{value=3, items=[Bundle[{item_id=1, item_na"])
    assert s.events[0].truncated and s.events[0].params["value"].value == "3"
    assert "cortado" in s.events[0].warnings()[0]


def test_multiline_value():
    pre = "12-31 10:00:00.000  8120  8150 I FA      : "
    s = run([pre + "Logging event (FE): msg, Bundle[{texto=hola", pre + "adios, n=1}]"])
    assert plain(s.events[0].params) == {"texto": "hola\nadios", "n": "1"} and not s.events[0].truncated


def test_other_apps_are_ignored():
    fe = "12-31 10:00:00.000  {}  8150 I FA      : Logging event (FE): login, Bundle[{{m=1}}]"
    assert run([fe.format(999)], procs={999: "com.otra.app"}).events == []
    rec = "12-31 10:00:00.000  2368  1 V FA-SVC  : Event recorded: Event{{appId='{}', name='login', params=Bundle[{{m=1}}]}}"
    assert run([rec.format("com.otra.app")]).events == []
    assert len(run([rec.format(PKG)]).events) == 1


def test_same_event_twice_stays_twice():
    f = "12-31 10:00:0{}.000  8120  8150 {} : {}"
    fe, svc = "Logging event (FE): tap, Bundle[{{b={}}}]", "Logging event: origin=app,name=tap,params=Bundle[{{b={}}}]"
    s = run([f.format(0, "I FA     ", fe.format(1)), f.format(0, "I FA     ", fe.format(1)),
             f.format(0, "V FA-SVC ", svc.format(1)), f.format(0, "V FA-SVC ", svc.format(1)),
             f.format(1, "I FA     ", fe.format(2)), f.format(1, "V FA-SVC ", svc.format(2))])
    assert [e.params["b"].value for e in s.events] == ["1", "1", "2"]


def test_upload_retry_and_brief_time_format():
    lines = sample()
    i = next(n for n, l in enumerate(lines) if "Uploading data" in l)
    j = next(n for n in range(i, len(lines)) if lines[n].endswith(": }"))
    assert len(run(lines[:j + 1] + lines[i:j + 1]).events) == 2
    s = run(["12-31 10:00:00.000 V/FA      ( 8120): Logging event (FE): screen_view(_vs), Bundle[{_o=auto, _sc=Main}]"])
    assert plain(s.events[0].params) == {"ga_event_origin": "auto", "ga_screen_class": "Main"}


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            f(); print("ok", n)
