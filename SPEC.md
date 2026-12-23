# Spec: YouTube a MP3

## Objetivo
Aplicación web local y sencilla que convierte enlaces de videos de YouTube en
archivos MP3 (192 kbps) descargables. Pensada como proyecto de programación:
se arranca con un comando, la interfaz está en español y los archivos quedan
guardados en disco.

**Criterios de éxito**
- El usuario pega un enlace de YouTube válido y ve el progreso (en cola,
  descarga y conversión).
- Al terminar puede reproducir el MP3 y descargarlo con un clic.
- El MP3 queda guardado en `descargas/<id>/<título> [<videoid>].mp3`.
- Enlaces inválidos, videos privados/eliminados o fallos de red muestran un
  mensaje claro en español, sin romper la aplicación.
- La interfaz funciona en escritorio y móvil, con teclado y lector de pantalla.

## Supuestos
- App web local (Flask + HTML/CSS/JS sin paso de compilación), no app de escritorio.
- Un video por enlace: si el enlace incluye lista de reproducción, se ignora y
  se descarga solo el video. Los enlaces de listas puras se rechazan.
- Sin credenciales ni cookies de YouTube: videos privados o con restricción de
  edad no se descargan.
- `ffmpeg` se toma de `imageio-ffmpeg` (rueda de pip), así no hay que instalarlo
  por separado. `node` es opcional y se detecta automáticamente.
- Solo se aceptan dominios de YouTube; el enlace se normaliza a
  `https://www.youtube.com/watch?v=<id>` antes de pasarlo a yt-dlp.

## Stack
- Python 3.10+ (probado con 3.15), Flask 3.1, yt-dlp 2026.12.12,
  imageio-ffmpeg 0.8.2, pytest 9.2.
- Frontend: HTML + CSS + JavaScript vanilla (sin dependencias externas).

## Comandos
```powershell
# Instalación (Windows PowerShell)
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# Ejecutar
.\.venv\Scripts\python.exe app.py        # http://127.0.0.1:5000

# Pruebas
.\.venv\Scripts\python.exe -m pytest -q
```

## Estructura
```
app.py               → fábrica de la app Flask y rutas HTTP/JSON
downloader.py        → validación de enlaces, JobManager, yt-dlp y mensajes de error
templates/index.html → interfaz (formulario, panel de progreso, historial)
static/styles.css    → estilos (tema claro/oscuro, responsive)
static/app.js        → envío del enlace, sondeo de progreso y descarga
tests/test_app.py    → pruebas de validación, API y flujo completo (sin red)
descargas/           → salida de los MP3 (se crea al arrancar, ignorada por git)
SPEC.md, README.md   → especificación y guía de uso
```

## Estilo de código
- Identificadores en inglés, docstrings y mensajes al usuario en español.
- Funciones pequeñas con una sola responsabilidad; sin estado global mutable
  salvo el gestor de trabajos encapsulado en `JobManager`.
- Ejemplo representativo:
```python
def validate_youtube_url(url: Any) -> str:
    """Valida un enlace de YouTube y lo normaliza a /watch?v=ID."""
    if not isinstance(url, str):
        raise InvalidUrlError(INVALID_URL_MESSAGE)
    ...
    return f"https://www.youtube.com/watch?v={video_id}"
```
- En el frontend se usa `textContent`/`createElement` para datos que vienen del
  servidor (títulos de video); nunca se inyecta HTML del usuario.

## Estrategia de pruebas
- `pytest` en `tests/test_app.py`.
- Unitarias: `validate_youtube_url` (enlaces válidos e inválidos) y
  `friendly_error` (traducción de errores de yt-dlp).
- Integración sin red: se inyecta un `runner` falso en `JobManager` y se prueban
  `POST /api/jobs`, `GET /api/jobs`, `GET /api/jobs/<id>`, descarga del archivo,
  audio en línea, 404, 409 mientras el trabajo sigue en curso y errores 400.
- Verificación manual de extremo a extremo con una descarga real de YouTube.

## Límites
- **Siempre:** validar el enlace antes de llamar a yt-dlp; ejecutar las pruebas
  antes de dar por terminado un cambio; no interpolar el enlace en una shell.
- **Consultar antes:** añadir dependencias nuevas o cambiar la API pública.
- **Nunca:** exponer rutas arbitrarias del sistema en las descargas, aceptar
  dominios ajenos a YouTube ni commitear la carpeta `.venv/` o `descargas/`.

## Preguntas abiertas
Ninguna bloqueante. Ajustes posibles si el profesor lo pide: otro bitrate
(constante en `downloader.py`), descarga de listas completas o empaquetado como
ejecutable de escritorio.
