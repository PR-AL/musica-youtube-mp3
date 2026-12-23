# YouTube a MP3

Aplicación web local y sencilla que convierte enlaces de videos de YouTube en
archivos **MP3 (192 kbps)** listos para reproducir y descargar. Está pensada
como proyecto de programación: se instala con `pip`, se arranca con un comando
y funciona íntegramente en tu computadora.

![Vista de la aplicación](docs/captura.png)

## Qué hace

- Acepta enlaces de YouTube (`youtube.com/watch`, `youtu.be`, Shorts, directos,
  embeds y YouTube Music) y los valida antes de descargar.
- Muestra el progreso en tiempo real: en cola, descarga y conversión a MP3.
- Al terminar permite **reproducir** el MP3 en la página y **descargarlo** con
  un clic.
- Guarda una copia en `descargas/<id>/<título> [<videoid>].mp3`.
- Muestra un historial con las últimas 8 conversiones mientras la aplicación
  está encendida.
- Traduce los errores de YouTube a mensajes claros en español (video privado,
  eliminado, restricción de edad, sin conexión, etc.).
- Interfaz adaptable a celular, con tema claro/oscuro automático y navegación
  por teclado.

## Requisitos

- **Python 3.10 o superior** (probado con Python 3.15).
- Conexión a internet.
- **Node.js (opcional pero recomendado):** yt-dlp lo usa para resolver los
  retos de JavaScript de YouTube. La aplicación lo detecta sola; si no está
  instalado, sigue funcionando en la mayoría de los casos.
- **No hace falta instalar ffmpeg:** viene incluido en el paquete de Python
  `imageio-ffmpeg` que instala `requirements.txt`.

## Instalación y ejecución

### Opción A: Windows con doble clic

Haz doble clic en **`iniciar.bat`**. La primera vez crea el entorno virtual
`.venv/` e instala las dependencias; después solo arranca la aplicación.
Luego abre <http://127.0.0.1:5000> en tu navegador.

### Opción B: desde la terminal (Windows PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

En macOS o Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

Abre <http://127.0.0.1:5000> en el navegador. Para detener la aplicación pulsa
`Ctrl+C` en la terminal.

### Opción C: clonar desde GitHub (para compartir con compañeros)

Cada compañero ejecuta la aplicación **en su propia computadora**; no es un
servicio web público:

1. Descarga el repositorio como ZIP (botón **Code → Download ZIP**) o clónalo
   con `git clone <URL-del-repositorio>`.
2. Descomprime la carpeta y ejecuta `iniciar.bat` (Windows) o los comandos de
   la Opción B.
3. Abre <http://127.0.0.1:5000> y convierte tus propios enlaces.

> **Importante:** esta aplicación está pensada para ejecutarse en local. No la
> publiques como servicio web público para descargar videos de YouTube: va
> contra los Términos de Servicio de YouTube, puede infringir derechos de autor
> y YouTube suele bloquear las descargas desde servidores en la nube. Además,
> GitHub Pages solo aloja páginas estáticas y no puede ejecutar Flask.

## Cómo se usa

1. Copia el enlace de un video de YouTube.
2. Pégalo en el campo **Enlace del video** (puedes usar el botón **Pegar** o
   `Ctrl+V`) y pulsa **Convertir a MP3**.
3. Verás la barra de progreso: primero se descarga el audio y luego se
   convierte a MP3.
4. Cuando aparezca **¡Listo! Tu MP3 está preparado**, puedes escucharlo con el
   reproductor o pulsar **Descargar MP3**.
5. El archivo también queda guardado en la carpeta `descargas/` del proyecto.

## Configuración (opcional)

Se puede ajustar con variables de entorno:

| Variable | Valor por defecto | Descripción |
|---|---|---|
| `PORT` | `5000` | Puerto del servidor local. |
| `HOST` | `127.0.0.1` | Dirección de escucha. Solo local por seguridad. |
| `MUSICA_DOWNLOAD_DIR` | `./descargas` | Carpeta donde se guardan los MP3. |

Ejemplo en PowerShell:

```powershell
$env:PORT = "8080"
.\.venv\Scripts\python.exe app.py
```

El bitrate del MP3 (192 kbps) se cambia en `downloader.py`, dentro de
`_build_options` (`"preferredquality": "192"`).

## Estructura del proyecto

```
app.py               Rutas HTTP/JSON de Flask (interfaz, API y descarga de archivos)
downloader.py        Validación del enlace, JobManager, yt-dlp, ffmpeg y mensajes de error
templates/index.html Página única de la interfaz
static/styles.css    Estilos (tema claro/oscuro, responsive)
static/app.js        Envío del enlace, sondeo del progreso, historial y reproductor
tests/test_app.py    Pruebas automatizadas (sin conexión a internet)
iniciar.bat          Arranque con doble clic en Windows
requirements.txt     Dependencias de Python
SPEC.md              Especificación breve del proyecto
descargas/           MP3 generados (se crea automáticamente)
```

## API

| Método | Ruta | Descripción |
|---|---|---|
| `GET` | `/` | Interfaz web. |
| `POST` | `/api/jobs` | Crea una conversión. Cuerpo: `{"url": "https://..."}`. Responde `202` con el trabajo o `400` si el enlace no es válido. |
| `GET` | `/api/jobs` | Lista los trabajos, del más reciente al más antiguo. |
| `GET` | `/api/jobs/<id>` | Estado de un trabajo (`queued`, `downloading`, `converting`, `finished`, `error`), progreso, título y nombre del archivo. |
| `GET` | `/api/jobs/<id>/audio` | Devuelve el MP3 para el reproductor (`inline`, admite peticiones parciales). |
| `GET` | `/api/jobs/<id>/file` | Descarga el MP3 como adjunto. |

Las rutas de archivo responden `409` si el MP3 aún no está listo y `404` si el
trabajo no existe. Nunca se expone una ruta arbitraria del sistema: el archivo
se localiza a partir del identificador interno del trabajo.

## Pruebas

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Las pruebas cubren la validación de enlaces, la traducción de errores, la API
completa (incluidos errores `400`, `404`, `409` y `413`) y el flujo de descarga
con un descargador simulado, por lo que no necesitan internet. La descarga real
con yt-dlp se verificó manualmente de extremo a extremo.

## Cómo funciona (para explicar la tarea)

1. El navegador envía el enlace a Flask con `POST /api/jobs`.
2. `validate_youtube_url` comprueba que el dominio sea de YouTube, que exista
   un identificador de video válido y normaliza el enlace a
   `https://www.youtube.com/watch?v=<id>` (así se ignoran listas de
   reproducción y parámetros extra).
3. `JobManager` registra el trabajo y lo procesa en un hilo aparte: **yt-dlp**
   extrae la mejor pista de audio disponible y **ffmpeg** la convierte a MP3 de
   192 kbps. Los avances se reportan con *hooks* de progreso.
4. El frontend consulta `GET /api/jobs/<id>` cada 700 ms y actualiza la barra,
   el título y el estado.
5. Al terminar, Flask entrega el MP3 con `send_file`: como adjunto en
   `/file` y en línea (con soporte de `Range`) en `/audio`.

## Solución de problemas

- **"YouTube pidió verificar que no eres un robot":** ocurre más en redes
  compartidas o con VPN. Espera unos minutos, prueba con otro video o
  actualiza yt-dlp con `.\.venv\Scripts\python.exe -m pip install -U yt-dlp`.
- **El video es privado, tiene restricción de edad o es solo para miembros:**
  la aplicación no usa cuentas ni cookies de YouTube, así que esos videos no se
  pueden descargar. Prueba con otro.
- **Se queda mucho tiempo en "Obteniendo información…":** revisa tu conexión a
  internet y mira la terminal donde corre `python app.py`; suele ser un problema
  temporal de YouTube.
- **Algunos videos fallan o tardan más:** instala Node.js y reinicia la
  aplicación para que yt-dlp pueda resolver los retos de JavaScript de YouTube.
- **¿Dónde quedaron mis MP3?** En `descargas/`. Cada trabajo tiene su propia
  subcarpeta con el ID interno; el historial de la página tiene el botón de
  descarga de cada uno mientras el servidor siga encendido.
- **Puerto ocupado:** arranca con otro puerto, por ejemplo `$env:PORT = "8080"`.

## Aviso

Proyecto con fines educativos. Descarga solo contenido que tengas derecho a
usar (por ejemplo, videos de dominio público o con licencia Creative Commons) y
respeta los Términos de Servicio de YouTube. La aplicación no elude anuncios,
pagos ni restricciones de acceso.
