<p align="center"><img src="assets/icono.png" width="120" alt="HitParrot icon: a green parrot"></p>

<h1 align="center">HitParrot</h1>

<p align="center">See the Firebase / GA4 events that Android and iOS apps send, with their parameters, ecommerce data and user properties.</p>

<p align="center"><a href="#english">English</a> · <a href="#castellano">Castellano</a></p>

![Debug screen with the event list on the left and the ecommerce data of a purchase on the right](docs/debug.png)

<a id="english"></a>

# English

HitParrot is a desktop app written in Python. It works with apps you have installed from the store: you don't need their source code, a rooted phone or a jailbreak. The data is read and shown on your computer, and HitParrot doesn't send it anywhere else.

> The interface is in Spanish. Button names below appear as they do in the app, with a translation.

## What you can see

- **Parameters** of each event, with yours separated from the ones Firebase adds.
- **Ecommerce** fields and a table with the `items`.
- **User properties** active at the time of the event.
- **Upload details**, such as app version, app instance ID and consent signals.
- **Warnings** for common mistakes: `value` without `currency`, a `purchase` without `transaction_id`, missing `items`, and so on.

You can filter events, hide the automatic ones and export to JSON, CSV or the original log.

## Requirements

- Python 3.10 or later.
- Windows or macOS. It should also run on Linux.
- **Android:** a phone with USB debugging and a cable.
- **iOS:** an iPhone on the same Wi-Fi network as the computer. No cable, Mac or Xcode needed.

## Install and open

1. Install [Python](https://www.python.org/downloads/).
2. Download or clone this repository.
3. Open the app:
   - **Windows:** double-click `iniciar.bat`.
   - **macOS:** run `sh iniciar.command` in Terminal, from the project folder.
   - **Manually:**

     ```bash
     python -m pip install -r requirements.txt
     python main.py
     ```

The first launch takes a while because it installs the dependencies in a local `.venv` folder.

To look around without a phone, choose **Abrir un log guardado** (Open a saved log) and select `samples/ejemplo.log`. It contains made-up data.

## Debug an Android app

1. **Turn on USB debugging.** On the phone, go to Settings > About phone and tap *Build number* seven times. Then turn on *USB debugging* in Developer options. Names vary by manufacturer.
2. **Connect the phone** with a cable and accept the prompt on its screen.
3. In HitParrot, choose **Android** and select your device.
4. **Select the package.** You can search for it, or open the app on the phone and press **Usar la app abierta en el móvil** (Use the app open on the phone).
5. Press **Empezar debug** (Start debugging) and use the app. Events appear in real time.
6. Press **Terminar** (Finish) when you're done. HitParrot restores the phone's log and debug settings.

You don't need to install `adb`. If HitParrot can't find it, it downloads it to the project's `.adb` folder.

Two options are on by default:

| Option | What it does |
|---|---|
| **Reiniciar la app al empezar** (Restart the app) | Closes and reopens the app so that Firebase turns on its detailed log. It doesn't delete app data. |
| **Activar el modo debug de Firebase** (Firebase debug mode) | Events are uploaded almost immediately and show up in DebugView. Google excludes them from reports and from the daily BigQuery export. |

If the cable comes loose before you finish, debug mode stays on. Reconnect and press **Terminar**, or restart the phone.

## Debug an iOS app

On iOS, HitParrot runs a proxy on your computer and reads what the iPhone sends to Firebase. It only opens traffic to Firebase Analytics domains and to any domain you add. Everything else passes through encrypted.

### First-time setup

1. Connect the iPhone and the computer to the **same Wi-Fi network**.
2. In HitParrot, choose **iOS**. If the system asks whether Python can receive incoming connections, accept on private networks.
3. Scan the QR code and open the page in **Safari**.
4. **Download the certificate** and allow it.
5. **Install it:** Settings > *Profile Downloaded* > Install.
6. **Trust it:** Settings > General > About > *Certificate Trust Settings*, and turn on HitParrot. This is a separate step from installing it.
7. **Set the proxy:** Settings > Wi-Fi > ⓘ next to your network > *Configure Proxy* > Manual. Enter the server and port shown on the page.
8. Press **Probar** (Test) on the page. HitParrot ticks each step as it's completed.

On later sessions, only the proxy step is needed.

### Debugging

1. Press **Continuar** (Continue) in HitParrot.
2. Open the app on the iPhone, use it for a moment and **send it to the background**. It appears in the list after its first upload.
3. Select it and press **Empezar debug** (Start debugging).

**Events arrive in batches, not in real time.** If they take a while, send the app to the background again. The time shown is when the event happened, not when it was sent.

If the app sends its data to your own server-side domain, add that domain on the app selection screen.

### When you're done

- **Turn the proxy off:** Settings > Wi-Fi > ⓘ > *Configure Proxy* > Off. Otherwise the iPhone will have no internet on that network.
- If you won't use HitParrot again, **remove the certificate** in Settings > General > *VPN & Device Management*.

## Event status

| Status | Meaning |
|---|---|
| **Registrado** (Logged) | The app has fired the event. Android only. |
| **Enviado** (Sent) | The event is in a batch uploaded by the SDK. From then on, the real type of each parameter is known. |
| **Aviso** (Warning) | There is something to check. Select the event to see what. |

## Troubleshooting

**Android**

- **The phone isn't listed:** check USB debugging and accept the prompt on the phone. On Windows, some phones need the manufacturer's USB driver.
- **No events:** keep the restart option on, and check whether the app waits for the user to accept analytics consent.

**iOS**

- **The page doesn't open:** company or guest Wi-Fi, a VPN or a firewall may be blocking the connection. Try sharing the computer's internet connection with the iPhone.
- **The certificate is rejected:** repeat the trust step (step 6).
- **No uploads:** the app may use its own domain, wait for consent, not use Firebase, or block proxies.

If the log contains events that HitParrot doesn't show, the SDK's format may have changed. Export the original log and check `hitparrot/parser.py`.

## Privacy and security

- Exports and logs can contain personal data, such as user or device identifiers. Review them before sharing.
- The iOS certificate is created on your computer, in the `.hitparrot` folder of your user account. **Never share or publish that folder:** anyone who has it could read traffic from an iPhone that trusts the certificate.
- Use HitParrot only on your own devices and with apps you're allowed to analyze.

## Skins and music

The top menu has five skins (Default, Desierto, Torneo, Ninja and Retro Game) and two original chiptunes. Music is on by default, and you can turn it off with the button at the bottom right. HitParrot remembers your choices.

![Home screen with four of the skins](docs/skins.png)

## How it works

- **Android:** reads the log that the Firebase SDK writes on the phone (`FA` and `FA-SVC` tags) through `adb logcat`, and merges the lines that belong to the same event.
- **iOS:** reads uploads through [mitmproxy](https://mitmproxy.org/) and decodes their protobuf format, which Google doesn't document.

| Path | Contents |
|---|---|
| `hitparrot/adb.py` | Communication with the Android phone |
| `hitparrot/ios.py` | iOS proxy and setup page |
| `hitparrot/protobuf.py` | Decoder for iOS uploads |
| `hitparrot/parser.py` | Turns log lines into events, for both systems |
| `hitparrot/ui.py`, `skins.py`, `music.py` | Interface, skins and music |
| `tests/` | Tests: `python tests/test_parser.py` and `python tests/test_ios.py` |
| `tools/` | Scripts that generate the music |

## Credits

- iOS field numbers come from [lari/firebase-ga4-app-measurement-protobuf](https://github.com/lari/firebase-ga4-app-measurement-protobuf) and [michalnovacek96/flashlight](https://github.com/michalnovacek96/flashlight), both under the MIT license.
- Built with [PySide6](https://doc.qt.io/qtforpython-6/), [mitmproxy](https://mitmproxy.org/), [segno](https://github.com/heuer/segno) and [adbutils](https://github.com/openatx/adbutils).
- The Retro Game skin uses the Press Start 2P font, under the SIL Open Font License.

## License

HitParrot is released under the [MIT License](LICENSE). Third-party material keeps its own license: see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

HitParrot is an independent project, not affiliated with Google or Apple. Firebase, Google Analytics, Android, iOS and iPhone are trademarks of their respective owners.

---

<a id="castellano"></a>

# Castellano

HitParrot es una aplicación de escritorio hecha en Python. Funciona con las apps que tengas instaladas desde la tienda: no necesitas su código, ni un móvil rooteado, ni jailbreak. Los datos se leen y se muestran en tu ordenador, y HitParrot no los envía a ningún otro sitio.

## Qué puedes ver

- **Parámetros** de cada evento, con los tuyos separados de los que añade Firebase.
- **Ecommerce:** sus campos y una tabla con los `items`.
- **Propiedades de usuario** activas en el momento del evento.
- **Datos del envío**, como la versión de la app, el identificador de instancia y las señales de consentimiento.
- **Avisos** de errores habituales: `value` sin `currency`, `purchase` sin `transaction_id`, falta de `items`, etc.

Puedes filtrar los eventos, ocultar los automáticos y exportar a JSON, CSV o el log original.

## Requisitos

- Python 3.10 o posterior.
- Windows o macOS. También debería funcionar en Linux.
- **Android:** un móvil con depuración USB y un cable.
- **iOS:** un iPhone en la misma wifi que el ordenador. No hace falta cable, Mac ni Xcode.

## Instalar y abrir

1. Instala [Python](https://www.python.org/downloads/).
2. Descarga o clona este repositorio.
3. Abre la aplicación:
   - **Windows:** doble clic en `iniciar.bat`.
   - **macOS:** ejecuta `sh iniciar.command` en el Terminal, desde la carpeta del proyecto.
   - **A mano:**

     ```bash
     python -m pip install -r requirements.txt
     python main.py
     ```

La primera vez tarda un poco, porque instala las dependencias en una carpeta local `.venv`.

Para verla sin móvil, pulsa **Abrir un log guardado** y elige `samples/ejemplo.log`. Contiene datos inventados.

## Depurar una app Android

1. **Activa la depuración USB.** En el móvil, ve a Ajustes > Información del teléfono y toca siete veces *Número de compilación*. Después activa *Depuración USB* en Opciones de desarrollador. Los nombres cambian según el fabricante.
2. **Conecta el móvil** con el cable y acepta el aviso de su pantalla.
3. En HitParrot, elige **Android** y selecciona tu dispositivo.
4. **Selecciona el package.** Puedes buscarlo, o abrir la app en el móvil y pulsar **Usar la app abierta en el móvil**.
5. Pulsa **Empezar debug** y usa la app. Los eventos aparecen en tiempo real.
6. Al acabar, pulsa **Terminar**. HitParrot deja los ajustes de log y debug del móvil como estaban.

No hace falta instalar `adb`. Si HitParrot no lo encuentra, lo descarga en la carpeta `.adb` del proyecto.

Hay dos opciones activadas por defecto:

| Opción | Qué hace |
|---|---|
| **Reiniciar la app al empezar** | Cierra y vuelve a abrir la app para que Firebase active su log detallado. No borra datos. |
| **Activar el modo debug de Firebase** | Los eventos se envían casi al momento y se ven en DebugView. Google los excluye de los informes y de la exportación diaria a BigQuery. |

Si el cable se suelta antes de terminar, el modo debug sigue activo. Vuelve a conectar y pulsa **Terminar**, o reinicia el móvil.

## Depurar una app iOS

En iOS, HitParrot abre un proxy en tu ordenador y lee lo que el iPhone envía a Firebase. Solo abre el tráfico de los dominios de Firebase Analytics y de los que añadas tú. El resto pasa cifrado, sin abrirse.

### Configuración inicial

1. Conecta el iPhone y el ordenador a la **misma wifi**.
2. En HitParrot, elige **iOS**. Si el sistema pregunta si Python puede recibir conexiones, acepta en redes privadas.
3. Escanea el código QR y abre la página en **Safari**.
4. **Descarga el certificado** y elige *Permitir*.
5. **Instálalo:** Ajustes > *Perfil descargado* > Instalar.
6. **Confía en él:** Ajustes > General > Información > *Ajustes de confianza de los certificados*, y activa HitParrot. Es un paso distinto de instalarlo.
7. **Configura el proxy:** Ajustes > Wi-Fi > ⓘ junto a tu red > *Configurar proxy* > Manual. Escribe el servidor y el puerto que indica la página.
8. Pulsa **Probar** en la página. HitParrot marca cada paso cuando se completa.

En las siguientes sesiones solo hace falta el paso del proxy.

### Hacer debug

1. Pulsa **Continuar** en HitParrot.
2. Abre la app en el iPhone, úsala un momento y **mándala a segundo plano**. Aparecerá en la lista con su primer envío.
3. Selecciónala y pulsa **Empezar debug**.

**Los eventos llegan por lotes, no en tiempo real.** Si tardan, vuelve a mandar la app a segundo plano. La hora que se muestra es la del evento, no la del envío.

Si la app envía los datos a un dominio server-side propio, añádelo en la pantalla de selección de app.

### Al terminar

- **Quita el proxy:** Ajustes > Wi-Fi > ⓘ > *Configurar proxy* > Desactivado. Si no, el iPhone se quedará sin internet en esa red.
- Si no vas a volver a usar HitParrot, **borra el certificado** en Ajustes > General > *VPN y gestión de dispositivos*.

## Estado de los eventos

| Estado | Significado |
|---|---|
| **Registrado** | La app ha lanzado el evento. Solo en Android. |
| **Enviado** | El evento está en un lote enviado por el SDK. Desde ese momento se conoce el tipo real de cada parámetro. |
| **Aviso** | Hay algo que revisar. Selecciona el evento para ver qué es. |

## Problemas frecuentes

**Android**

- **El móvil no aparece:** revisa la depuración USB y acepta el aviso del móvil. En Windows, algunos necesitan el driver USB del fabricante.
- **No hay eventos:** deja activada la opción de reiniciar la app y comprueba si espera a que el usuario acepte el consentimiento de analítica.

**iOS**

- **La página no se abre:** puede bloquearla una wifi de empresa o de invitados, una VPN o un cortafuegos. Prueba a compartir con el iPhone la conexión a internet del ordenador.
- **El certificado se rechaza:** repite el paso de confianza (paso 6).
- **No llega ningún envío:** puede que la app use un dominio propio, espere el consentimiento, no tenga Firebase o bloquee los proxies.

Si en el log hay eventos que HitParrot no muestra, puede que haya cambiado el formato del SDK. Exporta el log original y revisa `hitparrot/parser.py`.

## Privacidad y seguridad

- Los logs y las exportaciones pueden contener datos personales, como identificadores de usuario o de dispositivo. Revísalos antes de compartirlos.
- El certificado de iOS se crea en tu ordenador, en la carpeta `.hitparrot` de tu usuario. **No compartas ni publiques esa carpeta:** quien la tenga podría leer el tráfico de un iPhone que confíe en el certificado.
- Usa HitParrot solo en tus dispositivos y con apps que tengas permiso para analizar.

## Skins y música

En el menú superior hay cinco skins (Default, Desierto, Torneo, Ninja y Retro Game) y dos canciones chiptune originales. La música viene encendida y se apaga con el botón de abajo a la derecha. HitParrot recuerda lo que elijas.

## Cómo funciona

- **Android:** lee con `adb logcat` el log que el SDK de Firebase escribe en el móvil (tags `FA` y `FA-SVC`) y une las líneas que pertenecen al mismo evento.
- **iOS:** lee los envíos con [mitmproxy](https://mitmproxy.org/) y descifra su formato protobuf, que Google no documenta.

| Ruta | Contenido |
|---|---|
| `hitparrot/adb.py` | Comunicación con el móvil Android |
| `hitparrot/ios.py` | Proxy de iOS y página de configuración |
| `hitparrot/protobuf.py` | Descifrado de los envíos de iOS |
| `hitparrot/parser.py` | Convierte las líneas del log en eventos, para los dos sistemas |
| `hitparrot/ui.py`, `skins.py`, `music.py` | Interfaz, skins y música |
| `tests/` | Pruebas: `python tests/test_parser.py` y `python tests/test_ios.py` |
| `tools/` | Scripts que generan la música |

## Créditos

- Los números de campo de iOS salen de [lari/firebase-ga4-app-measurement-protobuf](https://github.com/lari/firebase-ga4-app-measurement-protobuf) y [michalnovacek96/flashlight](https://github.com/michalnovacek96/flashlight), ambos con licencia MIT.
- Hecho con [PySide6](https://doc.qt.io/qtforpython-6/), [mitmproxy](https://mitmproxy.org/), [segno](https://github.com/heuer/segno) y [adbutils](https://github.com/openatx/adbutils).
- La skin Retro Game usa la fuente Press Start 2P, con licencia SIL Open Font License.

## Licencia

HitParrot se publica con la [licencia MIT](LICENSE). El material de terceros conserva la suya: consulta [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

HitParrot es un proyecto independiente, sin relación con Google ni Apple. Firebase, Google Analytics, Android, iOS y iPhone son marcas de sus respectivos dueños.
