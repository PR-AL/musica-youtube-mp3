"""Descarga de audio de YouTube y conversión a MP3.

Expone ``validate_youtube_url``, ``friendly_error`` y ``JobManager``. La
descarga se hace con yt-dlp y la conversión a MP3 con ffmpeg (incluido en el
paquete ``imageio-ffmpeg``).
"""
from __future__ import annotations

import logging
import re
import shutil
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse

import yt_dlp

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_DOWNLOAD_DIR = BASE_DIR / "descargas"

#: Dominios de YouTube aceptados. El enlace siempre se normaliza antes de usarlo.
YOUTUBE_HOSTS = frozenset({
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtube-nocookie.com",
    "www.youtube-nocookie.com",
})
SHORT_HOSTS = frozenset({"youtu.be", "www.youtu.be"})

VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_PATH_ID_RE = re.compile(r"^/(?:shorts|live|embed|v)/([A-Za-z0-9_-]{11})(?:/|$)")
MAX_URL_LENGTH = 2048

INVALID_URL_MESSAGE = (
    "El enlace no es válido. Pega el enlace de un video de YouTube, "
    "por ejemplo: https://www.youtube.com/watch?v=..."
)


class InvalidUrlError(ValueError):
    """El texto recibido no es un enlace válido a un video de YouTube."""


def validate_youtube_url(url: Any) -> str:
    """Valida un enlace de YouTube y lo normaliza a ``/watch?v=ID``.

    Acepta enlaces ``watch``, ``youtu.be``, Shorts, directos, embeds y
    ``music.youtube.com``. Lanza ``InvalidUrlError`` si el enlace no apunta a
    un video de YouTube (por ejemplo, listas de reproducción o canales).
    """
    if not isinstance(url, str):
        raise InvalidUrlError(INVALID_URL_MESSAGE)
    candidate = url.strip()
    if not candidate or len(candidate) > MAX_URL_LENGTH:
        raise InvalidUrlError(INVALID_URL_MESSAGE)
    if "://" not in candidate:
        candidate = f"https://{candidate}"

    try:
        parsed = urlparse(candidate)
        host = (parsed.hostname or "").lower()
    except ValueError as exc:
        raise InvalidUrlError(INVALID_URL_MESSAGE) from exc

    if parsed.scheme not in ("http", "https"):
        raise InvalidUrlError(INVALID_URL_MESSAGE)

    video_id: str | None = None
    if host in SHORT_HOSTS:
        segments = [segment for segment in parsed.path.split("/") if segment]
        if segments and VIDEO_ID_RE.fullmatch(segments[0]):
            video_id = segments[0]
    elif host in YOUTUBE_HOSTS:
        if parsed.path in ("/watch", "/watch/"):
            values = parse_qs(parsed.query).get("v", [])
            if values and VIDEO_ID_RE.fullmatch(values[0]):
                video_id = values[0]
        else:
            match = _PATH_ID_RE.match(parsed.path)
            if match:
                video_id = match.group(1)

    if not video_id:
        raise InvalidUrlError(INVALID_URL_MESSAGE)
    return f"https://www.youtube.com/watch?v={video_id}"


_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;]*m")
_YOUTUBE_PREFIX_RE = re.compile(r"^\[[^\]]+\]\s*(?:[A-Za-z0-9_-]{11}:\s*)?")


def friendly_error(exc: Exception) -> str:
    """Traduce los errores técnicos de yt-dlp a mensajes claros en español."""
    raw = _ANSI_ESCAPE_RE.sub("", str(exc)).strip()
    raw = re.sub(r"^ERROR:\s*", "", raw)
    low = raw.lower()

    if "private video" in low or "this video is private" in low:
        return "El video es privado y no se puede descargar."
    if "premium members" in low or "premium subscription" in low or "youtube premium" in low:
        return "El video es exclusivo de YouTube Premium y no se puede descargar."
    if "members-only" in low or "members only" in low or "join this channel" in low:
        return "El video es exclusivo para miembros del canal y no se puede descargar."
    if "confirm your age" in low or "age-restricted" in low or "age restricted" in low:
        return "El video tiene restricción de edad y no se puede descargar sin una cuenta verificada."
    if (
        "not a bot" in low
        or "sign in to confirm" in low
        or "use --cookies" in low
        or "login required" in low
    ):
        return (
            "YouTube pidió verificar que no eres un robot. Espera unos minutos e "
            "inténtalo de nuevo; si continúa, actualiza yt-dlp."
        )
    if (
        "available in your country" in low
        or "geo restrict" in low
        or "blocked it in your country" in low
        or "not available in your region" in low
    ):
        return "El video no está disponible en tu país."
    if (
        "live event" in low
        or "is live" in low
        or "premieres in" in low
        or "will begin" in low
    ):
        return "No se puede descargar un video en directo. Espera a que termine y vuelve a intentarlo."
    if "unsupported url" in low:
        return "El enlace no es compatible. Pega el enlace de un video de YouTube."
    if "requested format is not available" in low:
        return (
            "YouTube no ofreció ningún formato de audio para este video. "
            "Actualiza yt-dlp e inténtalo de nuevo."
        )
    if (
        "unavailable" in low
        or "has been removed" in low
        or "terminated" in low
        or "does not exist" in low
    ):
        return "El video no está disponible (puede haber sido eliminado o ser privado)."
    if "copyright" in low or "blocked" in low:
        return "El video está bloqueado por derechos de autor."
    if "http error 403" in low or "forbidden" in low:
        return "YouTube rechazó la solicitud. Inténtalo de nuevo en unos minutos o actualiza yt-dlp."
    if "timed out" in low or "timeout" in low:
        return "La conexión con YouTube tardó demasiado. Revisa tu internet e inténtalo de nuevo."
    if any(
        token in low
        for token in ("unable to download", "getaddrinfo", "connection", "network", "ssl", "remote end closed")
    ):
        return "No se pudo conectar con YouTube. Revisa tu conexión a internet e inténtalo de nuevo."

    cleaned = _YOUTUBE_PREFIX_RE.sub("", raw).strip()
    if len(cleaned) > 240:
        cleaned = cleaned[:237].rstrip() + "..."
    return f"No se pudo descargar el video: {cleaned}" if cleaned else "No se pudo descargar el video."


@dataclass
class Job:
    """Estado de una conversión. Los campos se actualizan desde el hilo de trabajo."""

    id: str
    url: str
    status: str = "queued"  # queued | downloading | converting | finished | error
    progress: float = 0.0
    title: str | None = None
    filename: str | None = None
    error: str | None = None
    created_at: float = field(default_factory=time.time)
    file_path: Path | None = field(default=None, repr=False)

    def to_dict(self) -> dict[str, Any]:
        """Representación JSON segura (nunca expone rutas del sistema)."""
        return {
            "id": self.id,
            "url": self.url,
            "status": self.status,
            "progress": round(self.progress, 1),
            "title": self.title,
            "filename": self.filename,
            "error": self.error,
            "created_at": self.created_at,
            "has_file": bool(self.file_path and self.file_path.is_file()),
        }


def find_ffmpeg() -> str | None:
    """Devuelve la ruta de ffmpeg; prefiere el binario incluido en imageio-ffmpeg."""
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # pragma: no cover - depende del entorno
        return shutil.which("ffmpeg")


class _YtDlpLogger:
    """Silencia la salida de yt-dlp hacia la consola y la envía al log de Python."""

    def debug(self, message: str) -> None:
        logger.debug(message)

    def info(self, message: str) -> None:
        logger.debug(message)

    def warning(self, message: str) -> None:
        logger.warning(message)

    def error(self, message: str) -> None:
        logger.debug(message)


class JobManager:
    """Gestiona trabajos de descarga en hilos separados.

    ``runner`` permite inyectar un descargador falso en las pruebas; por
    defecto se usa yt-dlp.
    """

    def __init__(
        self,
        download_dir: Path | str = DEFAULT_DOWNLOAD_DIR,
        *,
        max_workers: int = 2,
        runner: Callable[[Job], None] | None = None,
        ffmpeg_exe: str | None = None,
    ) -> None:
        self.download_dir = Path(download_dir)
        self.download_dir.mkdir(parents=True, exist_ok=True)
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()
        self._semaphore = threading.BoundedSemaphore(max(1, max_workers))
        self._runner = runner or self._process

        if runner is None:
            ffmpeg = ffmpeg_exe or find_ffmpeg()
            if not ffmpeg:
                raise RuntimeError(
                    "No se encontró ffmpeg. Instala las dependencias con: "
                    "pip install -r requirements.txt"
                )
            self._ffmpeg_exe: str | None = ffmpeg
        else:
            self._ffmpeg_exe = ffmpeg_exe

    # ------------------------------------------------------------------ API
    def create(self, url: str) -> Job:
        """Valida el enlace, registra el trabajo y lanza su procesamiento."""
        clean_url = validate_youtube_url(url)
        job = Job(id=uuid.uuid4().hex[:12], url=clean_url)
        with self._lock:
            self._jobs[job.id] = job
        thread = threading.Thread(
            target=self._run, args=(job,), name=f"job-{job.id}", daemon=True
        )
        thread.start()
        return job

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            return self._jobs.get(job_id)

    def list(self, limit: int = 20) -> list[Job]:
        """Trabajos más recientes primero."""
        with self._lock:
            jobs = sorted(self._jobs.values(), key=lambda j: j.created_at, reverse=True)
        return jobs[:limit]

    # ----------------------------------------------------------- internos
    def _update(self, job: Job, **changes: Any) -> None:
        with self._lock:
            for key, value in changes.items():
                setattr(job, key, value)

    def _run(self, job: Job) -> None:
        with self._semaphore:
            try:
                self._runner(job)
            except Exception as exc:  # noqa: BLE001 - cualquier fallo se reporta al usuario
                logger.exception("Fallo inesperado al procesar el trabajo %s", job.id)
                self._update(job, status="error", error=friendly_error(exc))

    def _process(self, job: Job) -> None:
        out_dir = self.download_dir / job.id
        out_dir.mkdir(parents=True, exist_ok=True)
        self._update(job, status="downloading", progress=0.0, error=None)

        try:
            with yt_dlp.YoutubeDL(self._build_options(job, out_dir)) as ydl:
                ydl.download([job.url])
        except yt_dlp.utils.DownloadError as exc:
            self._update(job, status="error", error=friendly_error(exc))
            shutil.rmtree(out_dir, ignore_errors=True)
            return

        mp3_files = sorted(
            out_dir.glob("*.mp3"), key=lambda path: path.stat().st_size, reverse=True
        )
        if not mp3_files:
            self._update(
                job, status="error", error="No se pudo generar el archivo MP3. Inténtalo de nuevo."
            )
            return

        final_path = mp3_files[0]
        self._update(
            job,
            status="finished",
            progress=100.0,
            filename=final_path.name,
            file_path=final_path,
        )

    def _build_options(self, job: Job, out_dir: Path) -> dict[str, Any]:
        options: dict[str, Any] = {
            "format": "bestaudio/best",
            # Título recortado para no superar el límite de ruta de Windows.
            "outtmpl": {"default": str(out_dir / "%(title).80s [%(id)s].%(ext)s")},
            "noplaylist": True,
            "postprocessors": [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": "192",
                }
            ],
            "windowsfilenames": True,
            "quiet": True,
            "no_warnings": True,
            "noprogress": True,
            "logger": _YtDlpLogger(),
            "retries": 3,
            "fragment_retries": 3,
            "socket_timeout": 30,
            "progress_hooks": [lambda data: self._on_progress(job, data)],
            "postprocessor_hooks": [lambda data: self._on_postprocess(job, data)],
            # yt-dlp recomienda permitir sus resolutores de retos para YouTube.
            "remote_components": {"ejs:github"},
        }
        if self._ffmpeg_exe:
            options["ffmpeg_location"] = self._ffmpeg_exe

        # Si hay Node.js disponible, se usa para resolver los retos de YouTube.
        node_path = shutil.which("node")
        if node_path:
            options["js_runtimes"] = {"node": {"path": node_path}}

        return options

    def _on_progress(self, job: Job, data: dict[str, Any]) -> None:
        info = data.get("info_dict") or {}
        changes: dict[str, Any] = {}
        title = info.get("title")
        if title and job.title != title:
            changes["title"] = title

        status = data.get("status")
        if status == "downloading":
            total = data.get("total_bytes") or data.get("total_bytes_estimate")
            downloaded = data.get("downloaded_bytes") or 0
            if total:
                # La descarga ocupa el tramo 0-85 % de la barra de progreso.
                changes["progress"] = max(0.0, min(85.0, downloaded / total * 85.0))
            changes["status"] = "downloading"
        elif status == "finished":
            changes["progress"] = 85.0
            changes["status"] = "converting"

        if changes:
            self._update(job, **changes)

    def _on_postprocess(self, job: Job, data: dict[str, Any]) -> None:
        info = data.get("info_dict") or {}
        changes: dict[str, Any] = {}
        title = info.get("title")
        if title and job.title != title:
            changes["title"] = title

        if data.get("status") == "started":
            changes["status"] = "converting"
            changes["progress"] = max(job.progress, 88.0)
        elif data.get("status") == "finished":
            changes["status"] = "converting"
            changes["progress"] = max(job.progress, 97.0)

        if changes:
            self._update(job, **changes)
