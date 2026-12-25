<p align="center">
  <img src="web/icon.png" alt="CamPC" width="120" height="120">
</p>

<h1 align="center">CamPC</h1>

<p align="center">
  Visor y grabador local para cámaras IP en Windows — <strong>Tapo, TP-Link VIGI, Hikvision, Dahua, Reolink, Imou y cualquier cámara ONVIF / RTSP</strong>.
</p>

---

## Características principales

- **Multimarca universal:**
  - **ONVIF automático (`🔍 Detectar modelo y PTZ`):** detecta marca, modelo, puerto ONVIF (`2020`, `80`, `8000`, `8899`, `8080`, `5000`), URL RTSP real y si la cámara tiene **movimiento PTZ** (muestra el botón **`🎮 Mover`** únicamente en cámaras motorizadas).
  - **RTSP personalizado:** pega cualquier URL `rtsp://...` para agregar cámaras de cualquier fabricante.
  - **Nativo `tapo://` y `vigi://`:** soporte de audio bidireccional (botón **`🎙️ Hablar`**) para TP-Link Tapo y VIGI.
- **Doble lente (ej. Tapo C246D):** separa `Fixed Lens` (`/stream1`) y `PT Lens` (`/stream6`) en pantalla dividida con el botón **`+ Agregar Lente 2`**.
- **Cuadrículas exactas autoajustables:** `1×1`, `2×2`, `3×3`, `4×4` y `5×5` (ideal para 1–25 cámaras), ajustadas automáticamente al alto de cualquier monitor **sin barra de desplazamiento**.
- **Grabación en vivo a MP4 (`⏺️ Grabar`):** graba el flujo H.264 directo de `go2rtc` a `.mp4` sin FFmpeg ni recodificación.
- **Reordenar paneles (`⋮⋮`):** arrastra y suelta las cámaras en el orden que quieras (guardado sin cortar video).
- **Gestión en caliente:** agregar, editar o eliminar una cámara **no apaga ni desconecta las demás**.
- **Picture-in-Picture inteligente:**
  - Botón **`🪟 PiP`** por cámara (haz clic en el video flotante para expandir a pantalla completa).
  - Al pulsar **`—` (minimizar)** la ventana principal, se convierte en una **mini ventana flotante (`460×290`) siempre encima** en la esquina inferior derecha.

---

## Instalación rápida en Windows (sin instalar Python)

1. Descarga **`CamPC_Public_Setup.exe`** desde **[Releases](../../releases/latest)**.
2. Ejecútalo y sigue el asistente en español (no requiere administrador; se instala por usuario en `%LocalAppData%\TapoVisorPC`).
   - *Windows SmartScreen:* si aparece *"Windows protegió su PC"*, pulsa **Más información → Ejecutar de todas formas** (instalador open-source sin firma comercial).
3. Abre **CamPC** y agrega tus cámaras dentro de la misma red local.

> **Privacidad:** el instalador público **no incluye cámaras ni contraseñas**. Todo se guarda únicamente en tu PC (`cameras.json`).

---

## Cómo conectar tus cámaras

### Opción A — Cualquier marca por ONVIF / RTSP (Hikvision, Dahua, Reolink, Imou, Tapo, VIGI)
1. Asegúrate de tener activado **ONVIF / RTSP** en la cámara (en **Tapo**: *Ajustes → Ajustes avanzados → Cuenta de cámara*).
2. En **CamPC**, pulsa **`+ Agregar Cámara`** (o **`🔍 Buscar en Red`**).
3. Escribe la **IP**, el **usuario y contraseña local de la cámara** y pulsa **`🔍 Detectar modelo y PTZ (ONVIF)`**.
   - CamPC detectará automáticamente la marca/modelo, el puerto ONVIF y si debe activar el botón **`🎮 Mover` (PTZ)**.
4. Para cámaras distintas de Tapo, selecciona **`RTSP personalizado (cualquier marca IP)`** (al detectar por ONVIF se rellenará la URL RTSP automáticamente).

### Opción B — Cámaras Tapo / VIGI con micrófono (Hablar)
1. Pulsa **`🔑 Clave Tapo`** e ingresa la contraseña de tu cuenta TP-Link (se guarda localmente en formato hash SHA256/MD5).
2. Selecciona **`Tapo con Micrófono (SHA256)`** o **`TP-Link VIGI (vigi://)`**.

### Opción C — Cámaras de doble lente (ej. Tapo C246D)
1. Activa **Cuenta de cámara** en la app Tapo para abrir los puertos `554` (RTSP) y `2020` (ONVIF).
2. Configura la cámara en modo **`RTSP Tapo / estándar`**, `Lente 1 — Fija (stream1/2)`, y guarda.
3. Vuelve a abrir **⚙️** y pulsa **`+ Agregar Lente 2`** para añadir automáticamente `Lente 2 — Móvil / PT (stream6/7)`.

---

## English Summary

**CamPC** is a lightweight, ad-free local Windows IP camera viewer powered by [go2rtc](https://github.com/AlexxIT/go2rtc). It works with **TP-Link Tapo** (including two-way audio and **dual-lens C246D**), **TP-Link VIGI**, and **any ONVIF/RTSP camera** (Hikvision, Dahua, Reolink, Imou, etc.). Features automatic ONVIF model/PTZ/stream detection, direct live **MP4 recording**, exact auto-fitting `1×1`–`5×5` grids, drag-and-drop card reordering, hot add/edit/delete without disconnecting other cameras, and auto mini-PiP on minimize.

Download **`CamPC_Public_Setup.exe`** from **[Releases](../../releases/latest)**. No Python install or admin rights required.

---

## Créditos y licencia

- Código de **CamPC** bajo licencia **MIT** — ver [LICENSE](LICENSE).
- Usa **[go2rtc](https://github.com/AlexxIT/go2rtc)** (MIT) y **Python Embeddable** (PSF).
- Proyecto independiente, **no afiliado** con TP-Link, Tapo, Hikvision, Dahua, Reolink ni otros fabricantes.
