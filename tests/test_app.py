"""Pruebas de la aplicación YouTube a MP3 (sin conexión a internet)."""
from __future__ import annotations

import threading
import time

import pytest
import yt_dlp

from app import create_app
from downloader import InvalidUrlError, JobManager, friendly_error, validate_youtube_url

VIDEO_ID = "dQw4w9WgXcQ"
WATCH_URL = f"https://www.youtube.com/watch?v={VIDEO_ID}"


# --------------------------------------------------------------------------
# Utilidades
# --------------------------------------------------------------------------


def make_client(tmp_path, runner):
    """Crea un cliente de pruebas con un JobManager que usa ``runner``."""
    download_dir = tmp_path / "descargas"
    manager = JobManager(download_dir, runner=runner)
    app = create_app(manager=manager)
    app.config.update(TESTING=True)
    return app.test_client(), download_dir


def wait_for_status(client, job_id, timeout=5.0):
    """Espera a que el trabajo salga de los estados activos y devuelve su JSON."""
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        last = client.get(f"/api/jobs/{job_id}").get_json()
        if last["status"] in ("finished", "error"):
            return last
        time.sleep(0.01)
    raise AssertionError(f"El trabajo no terminó a tiempo: {last}")


# --------------------------------------------------------------------------
# Validación de enlaces
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        f"https://www.youtube.com/watch?v={VIDEO_ID}",
        f"https://youtube.com/watch?v={VIDEO_ID}&t=42s",
        f"https://m.youtube.com/watch?v={VIDEO_ID}",
        f"https://music.youtube.com/watch?v={VIDEO_ID}&list=RDAMVM",
        f"https://youtu.be/{VIDEO_ID}?si=abc123",
        f"https://www.youtube.com/shorts/{VIDEO_ID}",
        f"https://www.youtube.com/live/{VIDEO_ID}?feature=share",
        f"https://www.youtube.com/embed/{VIDEO_ID}",
        f"https://www.youtube-nocookie.com/embed/{VIDEO_ID}",
        f"  youtube.com/watch?v={VIDEO_ID}  ",
    ],
)
def test_validate_youtube_url_accepts_valid_links(url):
    assert validate_youtube_url(url) == WATCH_URL


@pytest.mark.parametrize(
    "url",
    [
        "",
        "   ",
        None,
        123,
        "https://vimeo.com/123456",
        f"https://evil.com/watch?v={VIDEO_ID}",
        f"https://youtube.com.evil.com/watch?v={VIDEO_ID}",
        "https://www.youtube.com/watch?v=short",
        "https://www.youtube.com/watch",
        "https://www.youtube.com/playlist?list=PL1234567890",
        "https://www.youtube.com/@un-canal",
        "https://www.youtube.com/channel/UC1234567890",
        f"https://www.youtube.com/watch?v={VIDEO_ID}1",  # 12 caracteres
        f"ftp://www.youtube.com/watch?v={VIDEO_ID}",
        "javascript:alert(1)",
        "https://youtu.be/",
        f"https://www.youtube.com/watch?v={VIDEO_ID}<script>",
        f"https://www.youtube.com/watch?v={VIDEO_ID}&" + "a" * 2100,
    ],
)
def test_validate_youtube_url_rejects_invalid_links(url):
    with pytest.raises(InvalidUrlError):
        validate_youtube_url(url)


# --------------------------------------------------------------------------
# Mensajes de error de yt-dlp
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw, expected_fragment",
    [
        ("ERROR: [youtube] abc: Private video. Sign in if you've been granted access", "privado"),
        ("ERROR: [youtube] abc: Sign in to confirm you're not a bot. Use --cookies", "robot"),
        ("ERROR: [youtube] abc: Sign in to confirm your age. This video may be inappropriate", "restricción de edad"),
        ("ERROR: [youtube] abc: Video unavailable", "no está disponible"),
        ("ERROR: [youtube] abc: This video is unavailable", "no está disponible"),
        ("ERROR: [youtube] abc: This live event will begin in 2 hours.", "directo"),
        ("ERROR: Unsupported URL: https://example.com/video", "no es compatible"),
        ("ERROR: unable to download video data: HTTP Error 403: Forbidden", "rechazó la solicitud"),
        ("ERROR: [youtube] abc: Requested format is not available. Use --list-formats", "ningún formato de audio"),
        ("ERROR: [youtube] abc: This video is only available to Music Premium members", "YouTube Premium"),
        ("ERROR: [youtube] abc: The uploader has not made this video available in your country", "país"),
        ("ERROR: [youtube] abc: This video has been removed by the uploader", "no está disponible"),
    ],
)
def test_friendly_error_translates_common_failures(raw, expected_fragment):
    message = friendly_error(yt_dlp.utils.DownloadError(raw))
    assert expected_fragment in message
    assert "ERROR:" not in message
    assert "\x1b[" not in message


def test_friendly_error_cleans_unknown_messages():
    raw = "\x1b[0;31mERROR:\x1b[0m [youtube] abc: Something odd happened"
    message = friendly_error(yt_dlp.utils.DownloadError(raw))
    assert "Something odd happened" in message
    assert "\x1b[" not in message
    assert "ERROR:" not in message


# --------------------------------------------------------------------------
# Página principal y API
# --------------------------------------------------------------------------


def test_index_page_loads(tmp_path):
    client, _ = make_client(tmp_path, runner=lambda job: None)
    response = client.get("/")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert 'lang="es"' in html
    assert "Convertir a MP3" in html
    assert "app.js" in html


def test_create_job_rejects_invalid_url(tmp_path):
    client, _ = make_client(tmp_path, runner=lambda job: None)

    response = client.post("/api/jobs", json={"url": "https://vimeo.com/123456"})

    assert response.status_code == 400
    assert "no es válido" in response.get_json()["error"]
    assert client.get("/api/jobs").get_json()["jobs"] == []


@pytest.mark.parametrize(
    "kwargs",
    [
        {"json": {}},
        {"json": {"url": ""}},
        {"json": {"url": 123}},
        {"data": "esto no es json", "content_type": "application/json"},
        {"data": "url=https://youtu.be/x", "content_type": "application/x-www-form-urlencoded"},
    ],
)
def test_create_job_rejects_missing_or_malformed_url(tmp_path, kwargs):
    client, _ = make_client(tmp_path, runner=lambda job: None)
    response = client.post("/api/jobs", **kwargs)
    assert response.status_code == 400
    assert "error" in response.get_json()


def test_unknown_job_returns_404(tmp_path):
    client, _ = make_client(tmp_path, runner=lambda job: None)
    for path in ("/api/jobs/no-existe", "/api/jobs/no-existe/file", "/api/jobs/no-existe/audio"):
        response = client.get(path)
        assert response.status_code == 404
        assert response.is_json


def test_unknown_api_route_returns_json_404(tmp_path):
    client, _ = make_client(tmp_path, runner=lambda job: None)
    response = client.get("/api/no-existe")
    assert response.status_code == 404
    assert response.is_json


def test_oversized_request_is_rejected(tmp_path):
    client, _ = make_client(tmp_path, runner=lambda job: None)
    response = client.post("/api/jobs", json={"url": WATCH_URL, "relleno": "x" * 9000})
    assert response.status_code == 413


# --------------------------------------------------------------------------
# Flujo completo con un descargador falso
# --------------------------------------------------------------------------


def test_full_flow_creates_downloads_and_lists_job(tmp_path):
    download_dir = tmp_path / "descargas"
    audio_bytes = b"ID3fake-mp3-data"

    def fake_runner(job):
        out_dir = download_dir / job.id
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / "Mi canción [dQw4w9WgXcQ].mp3"
        path.write_bytes(audio_bytes)
        job.title = "Mi canción"
        job.filename = path.name
        job.file_path = path
        job.progress = 100
        job.status = "finished"

    client, _ = make_client(tmp_path, runner=fake_runner)

    create = client.post("/api/jobs", json={"url": f"https://youtu.be/{VIDEO_ID}?si=abc"})
    assert create.status_code == 202
    created = create.get_json()
    assert created["url"] == WATCH_URL  # el enlace se normaliza
    job_id = created["id"]

    job = wait_for_status(client, job_id)
    assert job["status"] == "finished"
    assert job["progress"] == 100
    assert job["title"] == "Mi canción"
    assert job["filename"] == "Mi canción [dQw4w9WgXcQ].mp3"
    assert job["has_file"] is True
    assert job["error"] is None
    assert "file_path" not in job  # nunca se exponen rutas del sistema

    # Descarga como adjunto
    download = client.get(f"/api/jobs/{job_id}/file")
    assert download.status_code == 200
    assert download.mimetype == "audio/mpeg"
    assert download.data == audio_bytes
    disposition = download.headers["Content-Disposition"]
    assert disposition.startswith("attachment")
    assert "filename*=UTF-8''" in disposition

    # Reproducción en línea (admite peticiones parciales para el <audio>)
    stream = client.get(f"/api/jobs/{job_id}/audio")
    assert stream.status_code == 200
    assert stream.mimetype == "audio/mpeg"
    assert stream.headers["Content-Disposition"].startswith("inline")
    partial = client.get(f"/api/jobs/{job_id}/audio", headers={"Range": "bytes=0-3"})
    assert partial.status_code == 206
    assert partial.data == b"ID3f"

    # Historial
    listing = client.get("/api/jobs").get_json()["jobs"]
    assert [item["id"] for item in listing] == [job_id]


def test_file_is_not_ready_while_job_is_in_progress(tmp_path):
    download_dir = tmp_path / "descargas"
    started = threading.Event()
    release = threading.Event()

    def blocking_runner(job):
        started.set()
        assert release.wait(timeout=5), "La prueba no liberó el trabajo a tiempo"
        out_dir = download_dir / job.id
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / "audio.mp3"
        path.write_bytes(b"ID3data")
        job.filename = path.name
        job.file_path = path
        job.progress = 100
        job.status = "finished"

    client, _ = make_client(tmp_path, runner=blocking_runner)

    response = client.post("/api/jobs", json={"url": WATCH_URL})
    assert response.status_code == 202
    job_id = response.get_json()["id"]
    assert started.wait(timeout=2)

    assert client.get(f"/api/jobs/{job_id}/file").status_code == 409
    assert client.get(f"/api/jobs/{job_id}/audio").status_code == 409
    assert client.get(f"/api/jobs/{job_id}").get_json()["status"] in ("queued", "downloading")

    release.set()
    assert wait_for_status(client, job_id)["status"] == "finished"
    assert client.get(f"/api/jobs/{job_id}/file").status_code == 200


def test_failed_job_exposes_friendly_error(tmp_path):
    def failing_runner(job):
        raise yt_dlp.utils.DownloadError(
            "ERROR: [youtube] dQw4w9WgXcQ: Private video. Sign in if you've been granted access"
        )

    client, _ = make_client(tmp_path, runner=failing_runner)

    job_id = client.post("/api/jobs", json={"url": WATCH_URL}).get_json()["id"]
    job = wait_for_status(client, job_id)

    assert job["status"] == "error"
    assert "privado" in job["error"]
    assert job["has_file"] is False
    assert client.get(f"/api/jobs/{job_id}/file").status_code == 409
    assert client.get("/api/jobs").get_json()["jobs"][0]["status"] == "error"


def test_jobs_are_listed_newest_first(tmp_path):
    client, DOWNLOAD_DIR = make_client(tmp_path, runner=lambda job: None)
    first = client.post("/api/jobs", json={"url": WATCH_URL}).get_json()["id"]
    time.sleep(0.02)
    second = client.post(
        "/api/jobs", json={"url": f"https://youtu.be/{VIDEO_ID}?t=10"}
    ).get_json()["id"]

    ids = [job["id"] for job in client.get("/api/jobs").get_json()["jobs"]]
    assert ids == [second, first]


def test_manager_rejects_invalid_url_without_creating_job(tmp_path):
    manager = JobManager(tmp_path / "descargas", runner=lambda job: None)
    with pytest.raises(InvalidUrlError):
        manager.create("https://example.com/video")
    assert manager.list() == []
    assert manager.get("cualquiera") is None
