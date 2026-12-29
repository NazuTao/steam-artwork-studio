# Steam Artwork Studio

Editor local con **vista previa en tiempo real** para preparar el arte de tu perfil de Steam: **Artworks**, **Capturas 16:9** y **Workshop Showcases** con los tamaños y nombres exactos que pide Steam, comprimidos automáticamente por debajo de **5 MB** y listos para subir a mano.

- 100 % local: nada sale de tu ordenador, no hay cuentas ni nubes.
- **Sin subida automática a Steam**: la app genera los archivos, un ZIP y una carpeta local; tú los subes manualmente.
- Interfaz en español, sin dependencias de frontend ni paso de compilación (HTML/CSS/JS vanilla).

---

## Características

| Área | Qué incluye |
| --- | --- |
| Interfaz | Escritorio en **3 columnas** sin scroll de página: controles a la izquierda, editor en el centro y vista previa + exportación a la derecha. Cabecera con presets rápidos, *Cómo usar*, *+ Nuevo* y *Ajustes*. |
| Render principal | PNG, JPG, GIF animado y vídeo MP4/WebM (hasta 512 MB). |
| GIF animado | Pregunta al cargarlo: **PNG estático** (con frame elegible) o **GIF animado completo** recortado y comprimido. |
| Vídeo | En Artwork/Workshop se exporta como GIF animado comprimido; en Captura 16:9 eliges el instante exacto (`t`) y sale un PNG. |
| Fondo opcional | PNG, JPG, GIF, **WebP (estático o animado)** y **vídeo MP4/WebM**, con ajuste *Cubrir* o *Contener*, opacidad 0–100 % y interruptor *Mostrar en editor* (solo afecta al lienzo). |
| Fondo animado | Si el fondo es un GIF/WebP animado o un vídeo, la salida en Artwork/Workshop pasa a ser **GIF animado** (con el render fijo encima o también animado). En la **Captura 16:9** se captura el frame o instante elegido del fondo. |
| Calidad ↔ FPS | Prioridades **Calidad** (conserva 256 colores y reduce antes los fps), **Equilibrado** y **Más FPS** (mantiene el objetivo y reduce colores primero), con fps objetivo **10, 15 o 20**. |
| Bordes | Sin borde, borde simple (**Sólido**, **Doble**, **Neón** con grosor, radio, color y opacidad) o paquete **PNG/ZIP** con varios diseños, página, secuencia animada, ajuste y opacidad. |
| Encuadre | Zoom 1×–4× con rueda anclada al cursor, arrastre sobre el lienzo, doble clic para 100 %/200 %, zoom de vista 50 %–400 % y botón *Ajustar*. |
| Guías | Zona segura (8 %), cuadrícula de tercios y divisiones de split/tiras. |
| Avatar | Sube tu foto de perfil (PNG, JPG, WebP o GIF) solo para la vista previa de Steam; nunca se exporta. El marco de avatar queda como *API / Próximamente*. |
| Preview Maker | Simulador de perfil Steam (Artwork Middle + Right, Featured y captura) y de Workshop Showcase (5 tiras de 192 o 150 px). **Watermark solo en pantalla** (se puede desactivar en *Ajustes*). |
| Personalización | Nombre de perfil, nivel, avatar (color o foto), estilos/colores de borde, diseños ZIP, duración máxima del loop, prioridad/fps y lado 192/150 del showcase. |
| Exportación | Tarjetas compactas por archivo (nombre, resolución, peso, «Cabe en 5 MB», parámetros), exportación con progreso, descarga automática del ZIP, descarga individual y botón para abrir la carpeta local. |

---

## Requisitos

- **Python 3.10 o superior** (probado con 3.15) con `Flask` y `Pillow` (ver `requirements.txt`).
- **FFmpeg y FFprobe** en el `PATH` para videos y GIF animados:
  - Windows: `winget install Gyan.FFmpeg` y reinicia la terminal.
  - Sin FFmpeg la app abre igualmente, pero solo podrás exportar imágenes estáticas.
- Navegador moderno (Chrome, Edge, Firefox). El proyecto se ha probado con Chromium.

## Instalación y arranque

### Opción A: `iniciar.bat` (Windows)

Haz doble clic en `iniciar.bat`. El script comprueba Flask/Pillow, instala `requirements.txt` la primera vez si hace falta, arranca el servidor y abre el navegador.

### Opción B: manual

```powershell
cd "ruta\a\steam-artwork-studio"
python -m pip install -r requirements.txt
python app.py
```

Opciones de `app.py`:

```text
python app.py --port 8765     # puerto preferido (si está ocupado busca otro)
python app.py --no-browser    # no abrir el navegador automáticamente
python app.py --host 0.0.0.0  # escuchar en red local (por defecto solo 127.0.0.1)
```

La app se abre en `http://127.0.0.1:5000/`. Para cerrarla, pulsa `Ctrl+C` en la ventana donde se ejecuta.

---

## Cómo se usa

La interfaz se organiza en tres columnas: **Controles** (izquierda), **Editor** (centro) y **Preview & Exportación** (derecha). La cabecera tiene los presets rápidos (*Middle + Right*, *Featured*, *Workshop 192*, *Captura*), *Cómo usar*, *+ Nuevo* y *Ajustes*.

1. **Sube tu render** con el botón, arrastrándolo a la zona de subida o soltándolo sobre el lienzo. Si no tienes material a mano, usa **Demo estática** o **Demo GIF**.
2. **Elige la plantilla** en la cabecera o en el selector *Preset activo* de la columna izquierda (ver tabla). El lienzo muestra el encuadre exacto que se exportará.
3. **GIF animado**: al cargar un GIF la app pregunta si quieres *PNG estático* (y luego eliges el frame con el deslizador) o *GIF animado completo*. Puedes cambiarlo después en «Render principal». En Captura 16:9 solo se usa un frame fijo.
4. **Vídeo**: en Artwork/Workshop se anima automáticamente (GIF). En Captura 16:9 aparece un deslizador para congelar el frame en el segundo que quieras.
5. **Encuadre**: arrastra en el lienzo para mover, rueda para zoom, doble clic para alternar 100 %/200 % o usa los controles de *Zoom del render*. *Restablecer* vuelve a 100 % centrado.
6. **Fondo del perfil**: sube PNG, JPG, GIF, WebP (estático o animado) o vídeo MP4/WebM. Ajusta *Cubrir / Contener*, la **opacidad** (0–100 %) y el interruptor **Mostrar en el editor** (u *Ver Fondo* en la barra del lienzo). Un fondo animado convierte la salida en GIF animado; en la Captura 16:9 eliges el frame del fondo (GIF/WebP) o el instante (vídeo).
7. **Calidad ↔ FPS** (solo cuando la salida es GIF animado): duración máxima del loop (1–10 s), **prioridad** (*Calidad*, *Equilibrado*, *Más FPS*) y **FPS objetivo** (10, 15 o 20). El compresor respeta el límite de 5 MB de Steam sacrificando primero lo que marque la prioridad.
8. **Foto de perfil / Avatar**: sube una imagen para verla en la simulación del perfil (también en el mock del Showcase). Solo afecta a la vista previa; el marco de avatar es *API / Próximamente*.
9. **Bordes**: simple (sólido, doble o neón) o paquete PNG/ZIP con transparencia. En un ZIP con varios PNG ordenados (orden natural: `1`, `2`… `10`) puedes elegir diseño, activar *Secuencia animada* para repartirlos durante el loop y elegir ajuste *Contener / Cubrir / Estirar*.
10. **Guías**: activa zona segura, tercios o divisiones desde la barra del editor para colocar lo importante dentro de las zonas visibles de Steam.
11. **Preview Maker** (derecha): pestañas *Perfil* y *Showcase*. Con *Personalizar* cambias nombre, nivel y avatar de la simulación. En Showcase puedes alternar tiras de **192** o **150** px. El watermark diagonal y el sello «VISTA PREVIA» son solo de la simulación: **no se dibujan nunca en los archivos exportados** (y se pueden ocultar en *Ajustes*).
12. **Exporta**: la sección *Exportación* (abajo a la derecha) muestra tarjetas con el nombre, la resolución, el peso estimado y si «Cabe en 5 MB». Pulsa **Exportar PNG/GIF** (o `Ctrl` + `Enter`). Al terminar se descarga el ZIP automáticamente y se habilitan *Abrir carpeta* y *Descargar ZIP*.

### Atajos

| Atajo | Acción |
| --- | --- |
| `Ctrl` + `Enter` | Exportar |
| `F` | Ajustar vista (100 %) |
| `Esc` | Cerrar modales / personalizador |
| Rueda | Zoom del render en el punto del cursor |
| Arrastrar | Mover el encuadre |
| Doble clic | Alternar zoom 100 % / 200 % |

---

## Workshop

- En las plantillas Workshop el render se puede **mover libremente**; el hueco se rellena con el fondo o, si no hay, con un color oscuro.
- Para [Atelier Uploader](https://steamartworkatelier.com/guide#workshop) (extensión de terceros, no incluida ni afiliada) usa **Workshop 150**: espera tiras de 150 px.

---

## Plantillas y archivos generados

| Plantilla | Lienzo | Archivos exportados | Peso |
| --- | --- | --- | --- |
| Middle | 506 × 800 | `Artwork_Middle.png` / `.gif` | < 5 MB |
| Right | 100 × 800 | `Artwork_Right.png` / `.gif` | < 5 MB |
| Middle + Right | 615 × 800 (incluye el hueco de 9 px de Steam) | `Artwork_Middle` (x = 0) + `Artwork_Right` (x = 515); el hueco no se exporta | < 5 MB c/u |
| Featured | 630 × 800 | `Featured_Artwork.png` / `.gif` | < 5 MB |
| Workshop 192 | 960 × 800 | `Workshop_1` … `Workshop_5` (5 tiras de 192 × 800) | < 5 MB c/u |
| Workshop 150 | 750 × 800 | `Workshop_1` … `Workshop_5` (5 tiras de 150 × 800) | < 5 MB c/u |
| Captura 16:9 | 1920 × 1080 | `Screenshot.png` | sin límite de peso |

- La extensión es `.png` cuando la salida es estática y `.gif` cuando es animada (GIF de origen en modo animado, cualquier vídeo principal en plantillas distintas de Captura o un **fondo animado** —GIF, WebP animado o vídeo— visible bajo el render).
- El ZIP y la carpeta local comparten nombre: `<plantilla>_<AAAAMMDD>_<HHMMSS>_<ms>` (por ejemplo `split_20261227_195802_094.zip`). El ZIP se guarda junto a la carpeta, en `data/exports/`.

## Límites y compresión automática

- Tope estricto por artwork: **5 000 000 bytes** (`MAX_ARTWORK_BYTES`). Es el **límite de Steam** al subir Artworks y tiras de Workshop (no una restricción de Google); la interfaz muestra MB decimales (5,00 MB). Las Capturas 16:9 no tienen ese límite.
- **PNG**: se guarda sin pérdidas si cabe. Si no, se cuantiza (menos colores) hasta entrar en el límite y se marca como «PNG optimizado».
- **Fondo**: se escala con **LANCZOS** (igual que el render, también en el filtro de FFmpeg para vídeo) y se aplica la opacidad elegida antes de componer.
- **Recorte del fondo en Artwork** (Middle, Right, Featured y split): igual que Steam (método de [sapic](https://github.com/sapic/sapic)), el fondo va centrado; las imágenes a tamaño real y los **vídeos (y GIF/WebP animados 16:9) a 1920 px de ancho**, como los pinta Steam (un 4K se reduce a la mitad): Middle y Featured empiezan en x = ancho/2 − 465, Right en x = ancho/2 + 50 (495 y 1010 con 1920 px), todos en y = 256. Lo que se salga del fondo queda del color mate. Con *Contener* se ajusta el fondo completo. El editor muestra el fondo alrededor del lienzo y la vista previa de perfil usa las mismas coordenadas.
- **GIF animado** (base 10 fps y hasta 10 s de loop): el **fps objetivo** (10, 15 o 20) marca el máximo de fluidez y la **prioridad** decide qué se sacrifica primero para caber en 5 MB:
  - **Calidad**: mantiene 256 colores mientras baja fps (desde el objetivo hacia abajo) y solo al final recorta la duración.
  - **Equilibrado**: empieza en el objetivo con 256 colores y ajusta fps, colores y duración de forma proporcionada.
  - **Más FPS**: mantiene el objetivo de fps y reduce colores primero (y solo si aún no cabe, fps o duración).
  - Si el material animado (render o fondo) dura menos que el loop, cada capa repite su ciclo; si dura más, el loop la corta en *Duración máxima del loop*.
- La **estimación en vivo** muestrea frames para ser rápida; el peso definitivo se conoce al exportar. Las tarjetas indican si el archivo cabe, si «Se comprimirá al exportar» o si es «PNG optimizado», y muestran la prioridad/fps aplicados.
- La **Captura 16:9** no tiene límite de peso ni se comprime: es un PNG de 1920 × 1080. Con render de vídeo o GIF, o con fondo animado, se usa el frame o instante elegido.

---

## Personalización

- **Preview Maker**: nombre (hasta 22 caracteres), nivel (1–999), avatar (Aurora, Atardecer, Menta, Brasa) o **foto de perfil propia** (se guarda solo en el navegador como `data:` URL, no se sube al servidor ni se exporta). Se conserva al crear un proyecto nuevo.
- **Ajustes**: el botón *Ajustes* de la cabecera permite ocultar la marca de agua de la vista previa, restablecer la vista (guías, zoom, fondo visible) y recuerda el límite de 5 MB de Steam.
- **Calidad ↔ FPS**: `GIF_FPS_OPTIONS` (10, 15, 20), `MAX_GIF_FPS` y `GIF_PRIORITIES` (`quality`, `balanced`, `fps`) viven en `steam_studio/config.py` y se exponen en `/api/config`.
- **Bordes simples**: 3 estilos, grosor 2–48 px, radio 0–140 px, color libre (selector o hex `#RRGGBB`) y opacidad 30–100 %.
- **Paquetes de borde (ZIP)**: hasta 90 PNG (30 MB por PNG, 60 MB por ZIP), orden natural por nombre, con páginas excluidas/avisos si algo no es válido.
- **Plantillas y límites**: todos los tamaños, nombres de slot, `maxAnimSeconds`, `maxZoom`, `safeInsetRatio` y límites de subida viven en `steam_studio/config.py` (`TEMPLATES` y constantes). El frontend los recibe de `/api/config`, así que basta con editar ahí para añadir o ajustar plantillas (los slots se definen con `x`, `y`, `width`, `height`).
- **Textos y ayuda**: la guía rápida del botón *Cómo usar* está en `static/js/studio.js` (`openHelp`).
- **Temas y estilos**: variables CSS en `static/css/base.css` (`:root`) y estilos de cada zona en `layout.css` (estructura y lienzo) y `preview.css` (Preview Maker, tarjetas de exportación y barra superior).
- **Demos incluidas**: se generan con `python scripts/build_demo.py` en `assets/` (`demo_static.png` y `demo_anim.gif`).

## Estructura del proyecto

```text
steam-artwork-studio/
├─ app.py                  Lanzador local (puerto, navegador, aviso de FFmpeg)
├─ iniciar.bat             Arranque con doble clic en Windows
├─ requirements.txt        Flask y Pillow
├─ assets/                 Demos incluidas (PNG y GIF animado)
├─ scripts/build_demo.py   Regenera las demos
├─ steam_studio/
│  ├─ config.py            Plantillas, límites de Steam y rutas de datos
│  ├─ media.py             Carga y análisis de PNG/JPG/GIF/WebP/vídeo, previews y stills
│  ├─ borders.py           Extracción y orden de bordes PNG/ZIP
│  ├─ render.py            Composición (fondo/render/borde), estimación, compresión y exportación
│  └─ server.py            API Flask y servidor estático
├─ static/
│  ├─ index.html           Interfaz en 3 columnas (controles · editor · preview/exportación)
│  ├─ css/                 base.css, layout.css, preview.css
│  ├─ js/                  core.js, worlds.js, studio.js, app.js
│  └─ img/favicon.svg
├─ tests/test_api.py       Pruebas de integración del backend
└─ data/                   Se crea al arrancar: uploads, borders, exports, cache
```

## API local (resumen)

| Método y ruta | Uso |
| --- | --- |
| `GET /api/config`, `GET /api/health` | Configuración pública y estado (FFmpeg). |
| `POST /api/upload/main`, `/background`, `/border` | Subida multipart (`file`). |
| `POST /api/demo/static`, `/api/demo/animated` | Carga las demos incluidas. |
| `GET /api/media/<id>/preview`, `/still?frame=N` o `?t=seg` | Vista previa (incluye WebP y vídeo), frame de GIF/WebP animado o instante de vídeo. |
| `GET /api/borders/<id>/page/<n>` | Página PNG de un paquete de bordes. |
| `POST /api/estimate` | Estimación de pesos con el spec del proyecto. |
| `POST /api/export` → `GET /api/export/<jobId>` | Lanza la exportación y consulta el progreso. |
| `GET /api/download/<jobId>/<archivo>`, `/api/download-zip/<jobId>` | Archivos sueltos y ZIP. |
| `POST /api/open-folder/<jobId>` | Abre la carpeta de salida en el explorador. |

## Privacidad y carpeta `data/`

`data/` (o la carpeta de `SAS_DATA_DIR`) es **temporal**: subidas, bordes, miniaturas y exportaciones se borran al abrir y al cerrar la app (Ctrl+C o cerrando la ventana). Cerrar solo la pestaña del navegador no borra nada. Si ya hay otra ventana de la app abierta, la segunda no borra.

Lo que quieras conservar es el ZIP (o los archivos sueltos) que el navegador guarda en tu carpeta de **Descargas**.

## Pruebas

```powershell
python -m unittest discover -s tests -v
```

`tests/test_api.py` cubre config/health, demo estática y split, **recorte del fondo tipo Steam en el split**, formas de todas las plantillas estáticas, GIF en modo estático y animado, vídeo (GIF y captura), fondo con alfa, bordes simple/PNG/ZIP, compresión forzada de vídeo pesado, compresión compartida de Workshop animado, **fondo WebP estático y animado, opacidad del fondo, fondo de vídeo (Artwork ⇒ GIF, Captura con instante/frame elegido), prioridades Calidad/Equilibrado/Más FPS y fps objetivo 10/15/20**, errores de validación y la demo GIF animada. Las pruebas usan una carpeta temporal propia y necesitan FFmpeg para los casos de vídeo/GIF.

Durante el desarrollo también se validó la interfaz de extremo a extremo con Playwright (Chromium): layout de 3 columnas sin scroll de página a 1366×768 y 1920×1080, presets de cabecera y selector, zoom/arrastre, fondos WebP animados/vídeo con frame e instante en Captura, control calidad↔FPS, avatar en la vista previa, ajustes, ayuda, exportación GIF y PNG con descarga del ZIP e inspección de los archivos y proyecto nuevo, sin errores de consola.

## Limitaciones conocidas y próximamente

- **Subida automática a Steam**, **marcos de avatar** y **partículas**: aparecen como *Coming Soon*; no están implementadas. El flujo termina en el ZIP/carpeta local para que subas los archivos manualmente.
- Los vídeos se exportan como GIF sin audio. Un vídeo principal opaco tapa el fondo; un WebM VP9 con alfa sí se compone sobre el fondo.
- En la Captura 16:9 la salida es siempre PNG estático; si el render es un GIF/vídeo o el fondo es animado se elige el frame (GIF/WebP) o el instante (vídeo), que se comparte entre capas cuando ambas son vídeo.
- El fondo pesado (un vídeo largo o con mucho movimiento) hace más lento el render animado: el loop se limita con *Duración máxima del loop* y la compresión puede tardar varios segundos.
- No hay guardado de proyectos entre sesiones: la app mantiene el estado mientras la pestaña sigue abierta (la foto de perfil se guarda solo en memoria del navegador).
- Un GIF animado de salida muy largo o muy ruidoso puede quedar con pocos fps o con el loop recortado para cumplir los 5 MB; la app lo indica en los avisos de la exportación.

## Solución de problemas

- **«FFmpeg/FFprobe no están instalados…»**: instálalos con `winget install Gyan.FFmpeg`, cierra y vuelve a abrir la terminal para que el `PATH` se actualice.
- **El puerto 5000 está ocupado**: `app.py` elige otro automáticamente o usa `--port 8765`.
- **No se descarga el ZIP**: revisa que el navegador no esté bloqueando descargas automáticas para `127.0.0.1`; también puedes pulsar *Descargar ZIP* o *Abrir carpeta*.
- **Un ZIP de bordes se ignora en parte**: solo se aceptan PNG; los archivos grandes, ilegibles o no PNG se omiten y se avisa en pantalla. Los nombres se ordenan de forma natural (`borde_2` antes que `borde_10`).

## Versión optimizada (rendimiento)

- GIF/WebP animados sin transparencia: se crea `proxy.mp4` al subirlos y el navegador reproduce ese vídeo (antes pedía cada frame al servidor). El export usa el original.
- Con transparencia: el navegador anima el archivo original.
- Los `<video>` se reutilizan al redibujar; estimaciones en cola descartadas, frames de fondo en caché (hasta 192 MB) y GIF por slot codificados en paralelo.
- Sin `backdrop-filter` ni fondo decorativo animado.
