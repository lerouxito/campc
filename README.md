<p align="center">
  <img src="web/icon.png" alt="Tapo Visor PC" width="112" height="112">
</p>

<h1 align="center">Tapo Visor PC</h1>

Aplicación local para Windows (ligera, sin anuncios y sin emuladores) para ver cámaras **TP-Link Tapo** en tiempo real dentro de tu red local, con soporte para **doble lente (ej. Tapo C246D)**, **audio bidireccional (micrófono)**, **PTZ (ONVIF)**, **Picture-in-Picture (ventana flotante)**, **vistas `1×1` / `2×2` / `3×3` / `4×4` / `5×5`**, **reordenamiento arrastrando paneles (`⋮⋮`)** y **gestión en caliente** (agregar, editar o eliminar una cámara no apaga las demás).

---

## Instalación rápida en Windows (sin instalar Python)

1. Descarga **`TapoVisorPC_Public_Setup.exe`** desde la sección **[Releases](../../releases/latest)**.
2. Ejecuta el instalador y sigue el asistente en español.
   - No requiere permisos de administrador (se instala en `%LocalAppData%\TapoVisorPC`).
   - Incluye Python embebido y `go2rtc`.
   - *Nota de Windows SmartScreen:* al ser un instalador open-source sin firma digital comercial, Windows puede mostrar *"Windows protegió su PC"*. Haz clic en **Más información → Ejecutar de todas formas**.
3. Al finalizar, la app se abrirá automáticamente en `http://127.0.0.1:8090`.

> **Privacidad:** este instalador **no incluye ninguna cámara ni contraseña**. Todos tus datos y configuraciones se guardan únicamente en tu computadora dentro de `%LocalAppData%\TapoVisorPC\cameras.json`.

---

## Requisitos para que todo funcione

- **Windows 10 / 11 (64 bits)** y un navegador basado en Chromium (Microsoft Edge o Google Chrome).
- **Misma red local (Wi-Fi / LAN):** la computadora y las cámaras deben estar conectadas al mismo router o subred.
- *(Opcional, para cámaras en otra sede)*: necesitarás una VPN que conecte ambas redes (ej. **Tailscale** con *subnet router* o WireGuard) usando rangos de IP distintos (ej. `192.168.1.x` y `192.168.2.x`).

---

## Cómo conectar tus cámaras paso a paso

### 1. Encuentra la IP de cada cámara
Puedes hacer clic en **🔍 Buscar en Red** dentro de la app, o revisar en la app **Tapo** del celular:
> **Ajustes de cámara (⚙️) → Información del dispositivo → Dirección IP**

*(Recomendado: asigna una IP fija/estática por reserva DHCP en tu router para que las cámaras no cambien de IP.)*

### 2. Activar audio bidireccional (Hablar por micrófono — modo `tapo://`)
1. En **Tapo Visor PC**, pulsa **🔑 Clave Tapo**.
2. Ingresa la **contraseña de tu cuenta TP-Link / Tapo** (la misma con la que inicias sesión en la app del celular).
   - Se guarda localmente en `go2rtc.yaml` como hash **SHA256** (o MD5 para firmware antiguo).
3. Al agregar la cámara, selecciona **`Tapo con Micrófono — Firmware reciente (SHA256)`**.

### 3. Activar RTSP y movimiento PTZ (ONVIF)
En la app **Tapo** del celular, para cada cámara:
> **Ajustes de cámara (⚙️) → Ajustes avanzados → Cuenta de cámara**

Crea un **usuario y contraseña local** (distintos de tu cuenta TP-Link). Eso habilita:
- Puerto **`554` (RTSP)** — video directo y confiable.
- Puerto **`2020` (ONVIF)** — movimiento **PTZ (🎮 Mover)**.

Luego ingresa ese mismo usuario y contraseña en la sección **Cuenta local de Cámara** al editar la cámara en Tapo Visor PC.

### 4. Cámaras de doble lente (ej. Tapo C246D)
En modelos de doble lente como la **Tapo C246D**, las dos lentes se exponen por separado **únicamente por RTSP (puerto `554`)**:
- **Lente 1 (`Fixed Lens` / Gran angular):** `/stream1` (HD) y `/stream2` (Fluida)
- **Lente 2 (`PT Lens` / Móvil):** `/stream6` (HD) y `/stream7` (Fluida)

*(Por `tapo://` en el puerto `8800`, la C246D solo transmite una lente activa a la vez y ambas tarjetas terminarían mostrando la misma imagen.)*

**Configuración recomendada para ver ambas lentes lado a lado:**
1. Activa **Cuenta de cámara** en la app Tapo (paso 3) para abrir el puerto `554`.
2. En **Tapo Visor PC**, agrega o edita la cámara:
   - **Modo de conexión:** `Solo Video / Escucha (RTSP)`
   - **Lente / Canal:** `Lente 1 — Fija / Gran angular (Fixed Lens — RTSP stream1/2)`
   - Ingresa el **usuario y contraseña de Cuenta de cámara**.
   - Desmarca *Hablar* si usas modo RTSP y pulsa **Guardar**.
3. Vuelve a abrir **⚙️** en esa cámara y haz clic en **`+ Agregar Lente 2`**.
   - Se creará automáticamente la segunda tarjeta en **`Lente 2 — Móvil / PT (PT Lens — RTSP stream6/7)`** usando la misma IP y credenciales.
4. En las vistas **`2×2`**, **`3×3`** o **`4×4`** verás ambas lentes simultáneamente sin duplicarse.

---

## Controles y funciones

| Control | Función |
|---|---|
| **`1×1` / `2×2` / `3×3` / `4×4` / `5×5`** | Cambia el número de columnas de la cuadrícula |
| **`⋮⋮` (arrastrar encabezado)** | Mueve los paneles al orden que prefieras (se guarda automáticamente sin cortar video) |
| **🔇 / 🔊 Audio** | Activa o silencia el sonido de la cámara |
| **🎙️ Hablar** | Audio bidireccional hacia la cámara (requiere modo `tapo://`) |
| **🪟 PiP** | Abre la cámara en una ventana flotante siempre encima |
| **⛶ Pantalla** | Pantalla completa individual o del panel completo |
| **🎮 Mover** | Controles PTZ por ONVIF (requiere **Cuenta de cámara**) |
| **📸 Foto** | Descarga una captura en PNG |
| **⏺️ Grabar** | Graba el video en vivo directamente a un archivo **`.mp4`** descargable en tu PC |
| **🔄 Reconectar** | Reinicia el video de esa cámara al instante |
| **🚪 Abrir Puerta** | Dispara una URL webhook HTTP local opcional (ej. relé Shelly/Wi-Fi) |

---

## Solución de problemas

- **`dial tcp <IP>:8800: i/o timeout` (o `:554: i/o timeout`):**
  La PC no alcanza esa cámara. Verifica que esté encendida, en la **misma red Wi-Fi/LAN** que esta PC y que su IP no haya cambiado.
- **Ambas tarjetas de una C246D muestran la misma lente:**
  Cambia ambas tarjetas a modo **Solo Video / Escucha (RTSP)** con su **Cuenta de cámara** activa en la app Tapo.
- **El botón `Hablar` no funciona:**
  Asegúrate de abrir la app en `http://127.0.0.1:8090` o `http://localhost:8090`, usar modo `tapo://` (SHA256/MD5) y tener configurada la **Clave Tapo**.
- **El control PTZ (`Mover`) da error:**
  Verifica que creaste la **Cuenta de cámara** en la app Tapo y que el puerto `2020` esté accesible.

---

## Compilar desde el código fuente

1. Coloca `go2rtc_windows_amd64.exe` (desde [AlexxIT/go2rtc](https://github.com/AlexxIT/go2rtc/releases)) en `bin\`.
2. Ejecuta `Iniciar_Tapo_Visor.bat` (requiere Python 3.10+ o la carpeta `python\` embebida).
3. Para generar el instalador público con **Inno Setup 6**, abre y compila `installer\TapoVisorPC_Public.iss` (no incluye `cameras.json` ni `go2rtc.yaml`).

---

## English Summary

**Tapo Visor PC** is a lightweight, ad-free local Windows viewer for **TP-Link Tapo** cameras powered by [go2rtc](https://github.com/AlexxIT/go2rtc). It supports two-way audio (`tapo://`), **dual-lens cameras (such as the Tapo C246D via RTSP `/stream1` + `/stream6`)**, ONVIF PTZ, Picture-in-Picture, `1×1` / `2×2` / `3×3` / `4×4` / `5×5` grids, drag-and-drop card reordering (`⋮⋮`), and hot add/edit/delete without disconnecting other cameras.

1. Download and run **`TapoVisorPC_Public_Setup.exe`** from **[Releases](../../releases/latest)**. No Python install or admin rights required.
2. Make sure your PC and cameras are on the **same local network**.
3. For **microphone talkback**, set your Tapo cloud account password under **🔑 Clave Tapo**.
4. For **RTSP, ONVIF PTZ, and dual-lens C246D split view**, create a local **Camera Account** in the Tapo mobile app (*Settings → Advanced Settings → Camera Account*), switch the camera to **RTSP** mode, and click **`+ Agregar Lente 2`** to stream `/stream1` (Fixed Lens) and `/stream6` (PT Lens) side by side.

---

## Créditos y licencia

- Código de **Tapo Visor PC** bajo licencia **MIT** — ver [LICENSE](LICENSE).
- Incluye/usa **[go2rtc](https://github.com/AlexxIT/go2rtc)** (MIT) y **Python Embeddable** (PSF).
- Proyecto independiente, **no afiliado** con TP-Link / Tapo.
