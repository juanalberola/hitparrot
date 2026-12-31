"""Proxy para iPhone: lee los envíos de Firebase y deja pasar el resto sin abrirlo."""
from __future__ import annotations

import asyncio
import html
import json
import re
import socket
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .protobuf import DecodeError, decode

HOSTS = ("app-measurement.com", "app-analytics-services.com", "app-analytics-services-att.com")
TEST_PATH = "/hitparrot"
CA_NAME = "HitParrot"
CONF = Path.home() / ".hitparrot"                # el certificado es único de este ordenador
OLD_CONF = Path.home() / ".ga4-app-debug"         # nombre anterior de la app


class IosError(Exception):
    pass


def host_rules(extra=()) -> list[str]:
    return [rf"^(.+\.)?{re.escape(h)}(:\d+)?$" for h in (*HOSTS, *extra)]


def clean_host(text: str) -> str | None:
    """'https://sgtm.miweb.com/x' -> 'sgtm.miweb.com'"""
    h = re.sub(r"^\w+://", "", text.strip().lower()).split("/")[0].split(":")[0]
    return h if re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", h) else None


def _free_port(first: int, skip=()) -> int:
    for port in range(first, first + 20):
        if port in skip:
            continue
        with socket.socket() as s:
            if sys.platform != "win32":         # permite reutilizar el puerto recién cerrado
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("0.0.0.0", port))
                return port
            except OSError:
                continue
    raise IosError("No hay ningún puerto libre para el proxy.")


class _Addon:
    def __init__(self, owner):
        self.owner = owner

    def running(self):
        self.owner._ready.set()

    def http_connect(self, flow):
        self.owner.notify("connected")

    def tls_failed_client(self, data):
        self.owner.notify("untrusted")

    def request(self, flow):
        from mitmproxy import http
        host = flow.request.pretty_host
        if flow.request.scheme == "https" and self.owner.reads(host):
            self.owner.notify("trusted")
            if flow.request.path.split("?")[0] == TEST_PATH:
                flow.response = http.Response.make(200, _page_ok(), {"Content-Type": "text/html; charset=utf-8",
                                                                     "Cache-Control": "no-store"})
                return
        if flow.request.method != "POST" or not self.owner.reads(host):
            return
        path = flow.request.path.split("?")[0].rstrip("/")
        known = any(host == h or host.endswith("." + h) for h in HOSTS)
        if known and not path.endswith("/a"):
            return
        try:
            for app, count, lines in decode(flow.request.get_content(strict=False) or b""):
                self.owner.notify("upload", app, count, lines)
        except DecodeError:
            if known:
                self.owner.notify("unreadable")


class IosProxy:
    """Se arranca en un hilo. on_event(tipo, *datos) se llama desde hilos de trabajo."""

    def __init__(self, on_event, conf: Path = CONF):
        self.notify, self.conf = on_event, conf
        self.port = self.page_port = 0
        self.extra: list[str] = []
        self.seen = {"connected": False, "trusted": False}
        self._ready = threading.Event()
        self._error = ""
        self._loop = self._master = self._web = self._thread = None

    def reads(self, host: str) -> bool:
        return any(host == h or host.endswith("." + h) for h in (*HOSTS, *self.extra))

    # -- ciclo de vida
    def start(self):
        """Bloquea hasta que el proxy está listo."""
        try:
            from mitmproxy.certs import CertStore
        except ImportError:
            raise IosError("Falta mitmproxy. Cierra la app y ábrela con iniciar.bat o iniciar.command, o ejecuta: "
                           "python -m pip install -r requirements.txt")
        if self.conf == CONF and OLD_CONF.is_dir() and not CONF.exists():
            try:
                OLD_CONF.rename(CONF)            # así el iPhone sigue confiando en el mismo certificado
            except OSError:
                self.conf = OLD_CONF
        if not (self.conf / "mitmproxy-ca.pem").is_file():
            CertStore.create_store(self.conf, "mitmproxy", 2048, CA_NAME, f"{CA_NAME} ({_computer()})")
        self.port = _free_port(8888)
        self.page_port = _free_port(8889, skip=(self.port,))
        self._web = _Web(("0.0.0.0", self.page_port), _Handler)
        self._web.owner = self
        threading.Thread(target=self._web.serve_forever, daemon=True).start()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        if not self._ready.wait(20) or self._error:
            self.stop()
            raise IosError("No se ha podido arrancar el proxy. " + self._error)

    def _run(self):
        async def main():
            from mitmproxy.options import Options
            from mitmproxy.tools.dump import DumpMaster
            self._loop = asyncio.get_running_loop()
            opts = Options(listen_host="0.0.0.0", listen_port=self.port, confdir=str(self.conf))
            self._master = DumpMaster(opts, with_termlog=False, with_dumper=False)
            self._master.options.update(allow_hosts=host_rules(self.extra), connection_strategy="lazy",
                                        upstream_cert=False)
            self._master.addons.add(_Addon(self))
            await self._master.run()
        try:
            asyncio.run(main())
        except (Exception, SystemExit) as e:  # noqa: BLE001
            self._error = str(e) or type(e).__name__
            self._ready.set()

    def _in_loop(self, fn):
        if self._loop and not self._loop.is_closed():
            try:
                self._loop.call_soon_threadsafe(fn)
            except RuntimeError:
                pass

    def set_extra(self, hosts: list[str]):
        self.extra = hosts
        if self._master:
            self._in_loop(lambda: self._master.options.update(allow_hosts=host_rules(hosts)))

    def stop(self):
        if self._web:
            self._web.shutdown()
            self._web.server_close()
            self._web = None
        if self._master:
            async def close():
                # Sin esto el puerto seguiría ocupado y el iPhone tendría que cambiar su configuración.
                self._master.options.update(server=False)
                servers = self._master.addons.get("proxyserver").servers
                for _ in range(40):
                    if not any(s.is_running for s in servers):
                        break
                    await asyncio.sleep(.05)
                self._master.shutdown()
            self._in_loop(lambda: setattr(self, "_closing", self._loop.create_task(close())))
            if self._thread:
                self._thread.join(3)

    def certificate_name(self) -> str:
        """Nombre con el que aparece en Ajustes; los antiguos conservan el suyo."""
        from cryptography import x509
        cert = x509.load_pem_x509_certificate((self.conf / "mitmproxy-ca-cert.pem").read_bytes())
        names = cert.subject.get_attributes_for_oid(x509.NameOID.COMMON_NAME)
        return names[0].value if names else CA_NAME

    def certificate(self) -> bytes:
        from cryptography import x509
        from cryptography.hazmat.primitives.serialization import Encoding
        pem = (self.conf / "mitmproxy-ca-cert.pem").read_bytes()
        return x509.load_pem_x509_certificate(pem).public_bytes(Encoding.DER)


def _computer() -> str:
    return re.sub(r"[^\w\-]", "", socket.gethostname())[:20] or "PC"


# ------------------------------------------------------------ página que abre el iPhone
class _Web(ThreadingHTTPServer):
    daemon_threads = True
    owner: IosProxy


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        owner, path = self.server.owner, self.path.split("?")[0]
        if path == "/":
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
            owner.notify("page")
            self._send(_page(host, owner.port, owner.certificate_name()).encode(), "text/html; charset=utf-8")
        elif path == "/certificado.cer":
            self._send(owner.certificate(), "application/x-x509-ca-cert")
            owner.notify("certificate")
        else:
            self.send_error(404)

    def _send(self, body, kind):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


_CSS = """<!DOCTYPE html><html lang="es"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>HitParrot</title><style>
body{font:17px/1.45 -apple-system,system-ui,sans-serif;color:#17212B;background:#F3F6F8;margin:0;padding:24px 20px 48px}
h1{font-size:26px;margin:0 0 6px}p{margin:0 0 12px}ol{list-style:none;padding:0;margin:20px 0}
li{background:#fff;border:1px solid #D9E0E6;border-radius:12px;padding:16px;margin:0 0 12px}
h2{font-size:18px;margin:0 0 8px}a{display:block;text-align:center;background:#0B6E99;color:#fff;text-decoration:none;
font-weight:600;padding:14px;border-radius:10px}b.v{font:600 19px ui-monospace,monospace;user-select:all;-webkit-user-select:all}
.m{color:#5C6B7A}</style>"""


def _page(host: str, port: int, cert: str) -> str:
    return _CSS + f"""<h1>Conecta este iPhone</h1>
<p class="m">Abre esta página en Safari. Los pasos 1 a 3 solo hacen falta la primera vez.</p><ol>
<li><h2>1. Descarga el certificado</h2><p>Pulsa el botón y elige <b>Permitir</b>.</p>
<a href="/certificado.cer">Descargar certificado</a></li>
<li><h2>2. Instálalo</h2><p>Ajustes &gt; <b>Perfil descargado</b> &gt; Instalar.</p>
<p class="m">Si no aparece: Ajustes &gt; General &gt; VPN y gestión de dispositivos.</p></li>
<li><h2>3. Confía en él</h2><p>Ajustes &gt; General &gt; Información &gt; <b>Ajustes de confianza de los certificados</b>
 (abajo del todo). Activa {html.escape(cert)}.</p></li>
<li><h2>4. Configura el proxy</h2><p>Ajustes &gt; Wi-Fi &gt; ⓘ junto a tu red &gt; <b>Configurar proxy</b> &gt; Manual.</p>
<p>Servidor: <b class="v">{html.escape(host)}</b><br>Puerto: <b class="v">{port}</b></p><p>Pulsa Guardar.</p></li>
<li><h2>5. Comprueba la conexión</h2><a href="https://{HOSTS[0]}{TEST_PATH}">Probar</a></li></ol>
<p class="m">Al terminar el debug, vuelve al paso 4 y deja el proxy en Desactivado. Si no, el iPhone se quedará sin
internet en esta wifi.</p></html>"""


def _page_ok() -> str:
    return _CSS + """<h1>Conexión correcta</h1><p>Vuelve al ordenador y pulsa Continuar.</p>
<p class="m">Después abre la app que quieres depurar. Firebase envía los eventos por lotes: si tardan, manda la app a
segundo plano.</p></html>"""
