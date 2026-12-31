"""Convierte las líneas de logcat (tags FA y FA-SVC) en eventos GA4.

El SDK de Firebase escribe cada evento varias veces, y aquí se unen en uno solo:
  fe      Logging event (FE): nombre, Bundle[{...}]              (proceso de la app)
  svc     Logging event: origin=app,name=...,params=Bundle[{...}] (servicio)
  rec     Event recorded: Event{appId='...', name='...', ...}     (servicio)
  upload  Uploading data... batch { bundle { event {...} } }      (envío a Google)

Este módulo no depende de la interfaz ni de adb, así que servirá también para iOS
añadiendo otro lector de líneas.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

# ------------------------------------------------------------------ líneas
_THREADTIME = re.compile(
    r"^(?:\d{4}-)?(\d\d-\d\d \d\d:\d\d:\d\d\.\d{3})\d*\s+(\d+)\s+(\d+)\s+([VDIWEF])\s+(FA(?:-SVC)?)\s*: ?(.*)$")
_TIME = re.compile(
    r"^(\d\d-\d\d \d\d:\d\d:\d\d\.\d{3})\s+([VDIWEF])/(FA(?:-SVC)?)\s*\(\s*(\d+)\): ?(.*)$")


@dataclass
class LogLine:
    when: str
    pid: int
    tid: int
    level: str
    tag: str
    msg: str


def parse_line(raw: str) -> LogLine | None:
    raw = raw.rstrip("\r\n")
    m = _THREADTIME.match(raw)
    if m:
        return LogLine(m[1], int(m[2]), int(m[3]), m[4], m[5], m[6])
    m = _TIME.match(raw)
    if m:
        return LogLine(m[1], int(m[4]), 0, m[2], m[3], m[5])
    return None


# ------------------------------------------------------------------ nombres
# Versiones antiguas del SDK escriben solo el alias corto.
ALIASES = {
    "_o": "ga_event_origin", "_sc": "ga_screen_class", "_si": "ga_screen_id", "_sn": "ga_screen",
    "_pc": "ga_previous_class", "_pi": "ga_previous_id", "_pn": "ga_previous_screen",
    "_et": "engagement_time_msec", "_sid": "ga_session_id", "_sno": "ga_session_number",
    "_err": "firebase_error", "_ev": "firebase_error_value", "_el": "firebase_error_length",
    "_dbg": "ga_debug", "_r": "realtime", "_c": "ga_conversion", "_id": "user_id",
    "_fot": "first_open_time", "_fi": "first_open_after_install", "_lte": "lifetime_user_engagement",
    "_se": "session_user_engagement", "_npa": "non_personalized_ads",
    "_mst": "manual_screen_tracking", "_fr": "first_run", "_pv": "previous_app_version",
    "_ldl": "last_deep_link_referrer", "_lgclid": "last_gclid", "_eid": "ad_event_id",
}
EVENT_ALIASES = {
    "_vs": "screen_view", "_e": "user_engagement", "_s": "session_start", "_f": "first_open",
    "_ab": "app_background", "_au": "app_update", "_ui": "app_remove", "_cd": "app_clear_data",
    "_err": "error", "_ae": "app_exception", "_ou": "os_update", "_cmp": "firebase_campaign",
    "_iap": "in_app_purchase", "_no": "notification_open", "_nr": "notification_receive",
    "_nd": "notification_dismiss", "_nf": "notification_foreground", "_v": "first_visit",
    "_ai": "ad_impression", "_ac": "ad_click", "_aq": "ad_query", "_ar": "ad_reward",
}
_NAME = re.compile(r"^(.*?)\((_\w+)\)$")


def split_name(raw: str, table: dict[str, str] = ALIASES) -> tuple[str, bool]:
    """'ga_screen_class(_sc)' -> ('ga_screen_class', True). El bool indica automático."""
    raw = raw.strip()
    if raw in ("_id", "user_id(_id)"):
        return "user_id", False                  # lo define la app con setUserId
    m = _NAME.match(raw)
    if m:
        return m[1], True
    if raw in table:
        return table[raw], True
    return raw, raw.startswith(("_", "ga_", "firebase_"))


# ------------------------------------------------------------------ Bundle[{...}]
@dataclass
class Param:
    value: object          # str | int | float | list[dict] | dict
    auto: bool = False
    type: str = ""         # solo se conoce cuando el evento aparece en el envío


_KEY = re.compile(r"([^\s=,{}\[\]]+)=")
_NEXT = re.compile(r", (?=[A-Za-z_][\w.\-]*(?:\(_\w+\))?=)")


class _Bundle:
    def __init__(self, text: str):
        self.s, self.i, self.truncated = text, 0, False

    def bundle(self, depth=0) -> dict[str, Param]:
        self.i += len("Bundle[{")
        out: dict[str, Param] = {}
        s = self.s
        while True:
            if s.startswith("}]", self.i):
                self.i += 2
                return out
            m = _KEY.match(s, self.i)
            if not m:
                self.truncated = True
                self.i = len(s)
                return out
            name, auto = split_name(m[1])
            self.i = m.end()
            out[name] = Param(self.value(depth), auto)
            if s.startswith(", ", self.i):
                self.i += 2
            elif self.i >= len(s):
                self.truncated = True
                return out

    def value(self, depth):
        s = self.s
        if s.startswith("Bundle[{", self.i):
            return plain(self.bundle(depth + 1))
        if s.startswith("[Bundle[{", self.i):
            self.i += 1
            items = []
            while s.startswith("Bundle[{", self.i):
                items.append(plain(self.bundle(depth + 1)))
                if s.startswith(", ", self.i):
                    self.i += 2
            if s.startswith("]", self.i):
                self.i += 1
            else:
                self.truncated = True
            return items
        # Texto libre: puede contener comas, corchetes o JSON. Termina en ", clave="
        # o en el cierre del Bundle, lo que ocurra antes.
        m = _NEXT.search(s, self.i)
        end = m.start() if m else len(s)
        close = self._close(depth, end)
        if close is not None:
            end = close
        elif not m:
            self.truncated = True
        val = s[self.i:end]
        self.i = end
        return val

    def _close(self, depth, limit):
        s = self.s
        if depth == 0:
            stripped = len(s.rstrip()) - 2
            return stripped if stripped >= self.i and limit == len(s) and s.startswith("}]", stripped) else None
        j = self.i
        while True:
            j = s.find("}]", j, limit + 2)
            if j < 0 or j > limit:
                return None
            rest = s[j + 2:]
            if not rest or rest.startswith(("]", "}]", ", Bundle[{")) or _NEXT.match(rest):
                return j
            j += 1


def plain(params: dict[str, Param]) -> dict:
    return {k: p.value for k, p in params.items()}


def parse_bundle(text: str) -> tuple[dict[str, Param], bool]:
    """Devuelve (parámetros, truncado)."""
    text = text.strip()
    if not text.startswith("Bundle[{"):
        return {}, text not in ("", "null", "Bundle[EMPTY_PARCEL]", "Bundle[mParcelledData=null]")
    p = _Bundle(text)
    out = p.bundle()
    return out, p.truncated


# ------------------------------------------------------------------ batch { ... }
class Node:
    """Nodo del texto 'batch { bundle { ... } }' que escribe FA-SVC."""

    def __init__(self):
        self.fields: dict[str, str] = {}
        self.children: list[tuple[str, Node]] = []

    def all(self, name):
        return [n for k, n in self.children if k == name]


_OPEN = re.compile(r"^\s*([\w\[\]()]+)\s*\{\s*$")
_FIELD = re.compile(r"^\s*([\w\[\]()]+): ?(.*)$")


def _dump(node: Node, depth=1) -> list[str]:
    pad = "  " * depth
    out = [f"{pad}{k}: {v}" for k, v in node.fields.items()]
    for k, child in node.children:
        out += [f"{pad}{k} {{", *_dump(child, depth + 1), f"{pad}}}"]
    return out


def _typed(node: Node):
    f = node.fields
    if f.get("string_value"):
        return f["string_value"], "string"
    if f.get("int_value"):
        try:
            return int(f["int_value"]), "int"
        except ValueError:
            return f["int_value"], "int"
    for k in ("double_value", "float_value"):
        if f.get(k):
            try:
                return float(f[k]), "double"
            except ValueError:
                return f[k], "double"
    return "", "string" if "string_value" in f else ""


def _node_param(node: Node) -> Param:
    _, auto = split_name(node.fields.get("name", ""))
    kids = node.all("param")
    if kids:
        if any("name" in k.fields for k in kids):
            return Param(_node_dict(kids), auto, "map")
        return Param([_node_dict(k.all("param")) for k in kids], auto, "array")
    value, typ = _typed(node)
    return Param(value, auto, typ)


def _node_dict(nodes) -> dict:
    return {split_name(n.fields.get("name", ""))[0]: _node_param(n).value for n in nodes}


# ------------------------------------------------------------------ eventos
ECOMMERCE = {
    "add_payment_info", "add_shipping_info", "add_to_cart", "add_to_wishlist", "begin_checkout",
    "purchase", "refund", "remove_from_cart", "select_item", "select_promotion", "view_cart",
    "view_item", "view_item_list", "view_promotion",
}
ECOMMERCE_PARAMS = (
    "transaction_id", "value", "currency", "tax", "shipping", "coupon", "affiliation",
    "payment_type", "shipping_tier", "item_list_id", "item_list_name", "promotion_id",
    "promotion_name", "creative_name", "creative_slot", "location_id",
)
_NEEDS_VALUE = ECOMMERCE - {"select_item", "select_promotion", "view_item_list", "view_promotion"}


@dataclass
class UserProp:
    value: object
    when: str = ""
    auto: bool = False


@dataclass
class Event:
    id: int
    name: str
    when: str
    params: dict[str, Param]
    auto: bool = False
    truncated: bool = False
    sources: set = field(default_factory=set)
    user_props: dict[str, UserProp] = field(default_factory=dict)
    bundle: dict[str, str] = field(default_factory=dict)
    raw: list[str] = field(default_factory=list)

    @property
    def uploaded(self) -> bool:
        return "upload" in self.sources

    @property
    def origin(self) -> str:
        p = self.params.get("ga_event_origin") or self.params.get("firebase_event_origin")
        return str(p.value) if p else ""

    @property
    def is_ecommerce(self) -> bool:
        return self.name in ECOMMERCE or self.items is not None

    @property
    def items(self) -> list | None:
        p = self.params.get("items")
        if p is None:
            return None
        if isinstance(p.value, list):
            return p.value
        return [p.value] if isinstance(p.value, dict) else []

    def warnings(self) -> list[str]:
        out = []
        val = lambda k: str(self.params[k].value).strip() if k in self.params else ""
        if self.truncated and not self.uploaded:
            out.append("Android ha cortado esta línea del log: puede faltar algún parámetro hasta que se envíe el evento.")
        if val("firebase_error"):
            out.append(f"Firebase ha rechazado algo en este evento (código {val('firebase_error')}, "
                       f"«{val('firebase_error_value')}»).")
        if self.name in ECOMMERCE and not (self.truncated and not self.uploaded):
            items = self.items
            if self.name == "purchase" and not val("transaction_id"):
                out.append("Falta transaction_id.")
            if self.name in _NEEDS_VALUE:
                if not val("value"):
                    out.append("Falta value.")
                elif not is_number(val("value")):
                    out.append(f"value no es numérico: «{val('value')}».")
                if val("value") and not val("currency"):
                    out.append("Hay value pero falta currency.")
            if self.params.get("value") and self.params["value"].type == "string":
                out.append("value se envía como texto, no como número.")
            if val("currency") and not re.fullmatch(r"[A-Z]{3}", val("currency")):
                out.append(f"currency no parece un código ISO de 3 letras: «{val('currency')}».")
            if items is None:
                if self.name not in ("refund", "select_promotion", "view_promotion"):
                    out.append("Falta items.")
            elif not items:
                out.append("items está vacío o no se puede leer.")
            else:
                bad = [str(n) for n, it in enumerate(items, 1)
                       if not (isinstance(it, dict) and (it.get("item_id") or it.get("item_name")))]
                if bad and self.name not in ("select_promotion", "view_promotion"):
                    out.append(f"Sin item_id ni item_name en el producto {', '.join(bad)}.")
        return out

    def to_dict(self) -> dict:
        return {
            "time": self.when, "event_name": self.name, "origin": self.origin, "uploaded": self.uploaded,
            "params": plain(self.params),
            "user_properties": {k: v.value for k, v in self.user_props.items()},
            "warnings": self.warnings(),
        }


def is_number(v) -> bool:
    try:
        float(str(v))
        return True
    except ValueError:
        return False


_FE = re.compile(r"^Logging event \(FE\): (.+?), (Bundle\[.*|null)$", re.S)
_SVC = re.compile(r"^Logging event: origin=([^,]*),name=(.+?),params=(.*)$", re.S)
_REC = re.compile(r"^Event recorded: Event\{appId='([^']*)', name='([^']*)', params=(.*)\}$", re.S)
_UP = re.compile(r"^Setting user property(?: \(FE\))?: ([^,]+), ?(.*)$", re.S)
_UPLOAD = re.compile(r"^Uploading data\. app, uncompressed size, data: ([^,]+),")
_MULTI = ("Logging event", "Event recorded: Event{")


class Session:
    """Estado de una sesión de debug. feed() devuelve los eventos nuevos o modificados."""

    def __init__(self, package: str | None = None, tz: timezone | None = None, start: float | None = None):
        self.package, self.tz, self.start = package, tz, start
        self.events: list[Event] = []
        self.user_props: dict[str, UserProp] = {}
        self._seen_uploads: set = set()
        self._pending: list | None = None        # línea con Bundle partido en varias
        self._batches: dict[tuple, list] = {}    # (pid, tid) -> [paquete, hora, líneas, profundidad]
        self._year = datetime.now().year

    # -- entrada
    def feed(self, line: LogLine, process: str | None = None) -> list[Event]:
        """process: nombre del proceso que escribe la línea; None si no se sabe."""
        changed: list[Event] = []
        key = (line.pid, line.tid)

        if key in self._batches and line.tag == "FA-SVC":
            b = self._batches[key]
            if line.msg.startswith((" ", "batch {", "}")) or not line.msg:
                b[2].append(line.msg)
                if _OPEN.match(line.msg):
                    b[3] += 1
                elif line.msg.strip() == "}":
                    b[3] -= 1
                    if b[3] == 0:
                        changed += self._finish_batch(key)
                return changed
            changed += self._finish_batch(key)

        if self._pending:
            p_line, p_proc = self._pending
            if (line.pid, line.tid, line.tag, line.when) == (p_line.pid, p_line.tid, p_line.tag, p_line.when) \
                    and not line.msg.startswith(_MULTI + ("Setting user", "Uploading", "Saving event")):
                p_line.msg += "\n" + line.msg
                if _complete(p_line.msg):
                    changed += self.flush()
                return changed
            changed += self.flush()

        if line.msg.startswith(_MULTI) and not _complete(line.msg):
            self._pending = [line, process]
            return changed
        return changed + self._message(line, process)

    def flush(self) -> list[Event]:
        """Procesa una línea incompleta que ya no va a continuar."""
        if not self._pending:
            return []
        line, proc = self._pending
        self._pending = None
        return self._message(line, proc)

    # -- mensajes
    def _own(self, process) -> bool:
        if self.package is None:
            return True
        return process is not None and (process == self.package or process.startswith(self.package + ":"))

    def _message(self, line: LogLine, process) -> list[Event]:
        msg, own = line.msg, self._own(process)
        if m := _FE.match(msg):
            return self._logged("fe", m[1], m[2], line, create=True) if own else []
        if m := _SVC.match(msg):
            # Si lo escribe Google Play Services no dice de qué app es: solo completa.
            return self._logged("svc", m[2], m[3], line, create=own, origin=m[1])
        if m := _REC.match(msg):
            return self._logged("rec", m[2], m[3], line, create=True) if self.package in (None, m[1]) else []
        if m := _UP.match(msg):
            if own:
                name, auto = split_name(m[1])
                self.user_props[name] = UserProp(m[2].strip(), line.when, auto)
            return []
        if m := _UPLOAD.match(msg):
            if self.package in (None, m[1].strip()):
                self._batches[(line.pid, line.tid)] = [m[1].strip(), line.when, [], 0]
        return []

    def _logged(self, source, raw_name, bundle, line, create, origin="") -> list[Event]:
        name, auto = split_name(raw_name, EVENT_ALIASES)
        params, truncated = parse_bundle(bundle)
        raw = f"{line.when} {line.tag}: {line.msg}"
        t = self._epoch(line.when)
        for ev in self.events[-60:]:
            if ev.name == name and source not in ev.sources and "upload" not in ev.sources \
                    and abs(self._epoch(ev.when) - t) < 5 and _compatible(ev.params, params):
                self._merge(ev, params)
                ev.sources.add(source)
                ev.truncated = ev.truncated and truncated
                ev.raw.append(raw)
                return [ev]
        if not create:
            return []
        if origin and "ga_event_origin" not in params and "firebase_event_origin" not in params:
            params["ga_event_origin"] = Param(origin, True)
        return [self._add(name, line.when, params, auto, truncated, source, raw)]

    def _add(self, name, when, params, auto, truncated, source, raw) -> Event:
        ev = Event(len(self.events) + 1, name, when, params, auto, truncated, {source},
                   dict(self.user_props), {}, [raw])
        self.events.append(ev)
        return ev

    @staticmethod
    def _merge(ev: Event, params: dict[str, Param]):
        for k, p in params.items():
            old = ev.params.get(k)
            if old is None or _opaque(old.value) or p.type:
                ev.params[k] = Param(p.value, p.auto or bool(old and old.auto), p.type)

    # -- envíos
    def _finish_batch(self, key) -> list[Event]:
        _, when, lines, _ = self._batches.pop(key)
        root = Node()
        stack = [root]
        for ln in lines:
            if m := _OPEN.match(ln):
                n = Node()
                stack[-1].children.append((m[1], n))
                stack.append(n)
            elif ln.strip() == "}":
                if len(stack) > 1:
                    stack.pop()
            elif m := _FIELD.match(ln):
                stack[-1].fields[m[1]] = m[2]
        changed = []
        for batch in root.all("batch"):
            for bundle in batch.all("bundle"):
                changed += self._bundle(bundle, when)
        return changed

    def _bundle(self, bundle: Node, when: str) -> list[Event]:
        props = {}
        for n in bundle.all("user_property") + bundle.all("user_attribute"):
            name, auto = split_name(n.fields.get("name", ""))
            ts = n.fields.get("set_timestamp_millis", "")
            props[name] = UserProp(_typed(n)[0], self._clock(ts) if ts.isdigit() else when, auto)
        changed = []
        for n in bundle.all("event"):
            name, auto = split_name(n.fields.get("name", ""), EVENT_ALIASES)
            ms = n.fields.get("timestamp_millis", "")
            text = "\n".join(_dump(n))
            if not name or (name, ms, text) in self._seen_uploads:
                continue                         # reintento del mismo envío
            self._seen_uploads.add((name, ms, text))
            t = int(ms) / 1000 if ms.isdigit() else None
            params = {split_name(p.fields.get("name", ""))[0]: _node_param(p) for p in n.all("param")}
            ev = self._match(name, t, params)
            if ev is None:
                if self.start and t and t < self.start - 2:
                    continue                     # evento anterior a esta sesión
                ev = self._add(name, self._clock(ms) if t else when, {}, auto, False, "upload",
                               f"Visto en el envío a Google de las {when[6:]}")
            self._merge(ev, params)
            ev.sources.add("upload")
            ev.raw.append("event {\n" + text + "\n}")
            ev.user_props = {**ev.user_props, **props}
            ev.bundle = dict(bundle.fields)
            changed.append(ev)
        # El envío manda sobre el estado, salvo cambios posteriores ya vistos en el log.
        for k, p in props.items():
            old = self.user_props.get(k)
            if old is None or self._epoch(old.when) <= self._epoch(p.when):
                self.user_props[k] = p
        return changed

    def _match(self, name, t, params) -> Event | None:
        best, best_d = None, 3.0
        for ev in self.events:
            if ev.name != name or "upload" in ev.sources or not _compatible(ev.params, params):
                continue
            d = 0.0 if t is None else abs(self._epoch(ev.when) - t)
            if self.tz is None:                  # log guardado: zona horaria desconocida
                d = min(d % 900, 900 - d % 900)
            if d < best_d:
                best, best_d = ev, d
        return best

    # -- horas
    def _epoch(self, when: str) -> float:
        # logcat no escribe el año: se elige el más cercano al inicio (cambio de año incluido).
        ref = self.start or datetime(self._year, 7, 1, tzinfo=timezone.utc).timestamp()
        options = []
        for year in ((self._year - 1, self._year, self._year + 1) if self.start else (self._year,)):
            try:
                dt = datetime.strptime(f"{year}-{when}", "%Y-%m-%d %H:%M:%S.%f")
            except ValueError:                   # 29 de febrero
                continue
            options.append(dt.replace(tzinfo=self.tz or timezone.utc).timestamp())
        return min(options, key=lambda x: abs(x - ref), default=ref)

    def _clock(self, ms: str) -> str:
        dt = datetime.fromtimestamp(int(ms) / 1000, self.tz)
        return dt.strftime("%m-%d %H:%M:%S.") + f"{dt.microsecond // 1000:03d}"


def _opaque(v) -> bool:
    return isinstance(v, str) and (v == "" or v.startswith(("[Landroid.os.", "[Ljava.lang.")))


def _complete(msg: str) -> bool:
    msg = msg.rstrip()
    return msg.endswith(("}]", "}]}", "null", "null}", "EMPTY_PARCEL]", "EMPTY_PARCEL]}")) or "Bundle[{" not in msg


def _compatible(a: dict[str, Param], b: dict[str, Param]) -> bool:
    """Evita unir dos eventos iguales y seguidos con valores distintos."""
    for k in a.keys() & b.keys():
        x, y = a[k], b[k]
        if x.auto or y.auto or isinstance(x.value, (list, dict)) or isinstance(y.value, (list, dict)) \
                or _opaque(x.value) or _opaque(y.value):
            continue
        if str(x.value) == str(y.value):
            continue
        if is_number(x.value) and is_number(y.value) and abs(float(x.value) - float(y.value)) < 1e-6:
            continue
        # Un texto cortado por Android o por el límite de 100 caracteres también cuenta como igual.
        sx, sy = str(x.value), str(y.value)
        if min(len(sx), len(sy)) >= 20 and (sx.startswith(sy.rstrip(".")) or sy.startswith(sx.rstrip("."))):
            continue
        return False
    return True


def parse_offset(text: str) -> timezone:
    """'+0100' -> timezone"""
    m = re.fullmatch(r"([+-])(\d\d):?(\d\d)", text.strip())
    if not m:
        return timezone.utc
    delta = timedelta(hours=int(m[2]), minutes=int(m[3]))
    return timezone(-delta if m[1] == "-" else delta)
