"""Aplicación web local para convertir videos de YouTube a MP3.

Uso:
    python app.py
    # Abre http://127.0.0.1:5000 en el navegador
"""
from __future__ import annotations

import os
from pathlib import Path

from flask import Flask, jsonify, render_template, request, send_file

from downloader import DEFAULT_DOWNLOAD_DIR, InvalidUrlError, Job, JobManager

MAX_REQUEST_BYTES = 8 * 1024  # el cuerpo solo lleva un enlace


def _audio_response(manager: JobManager, job_id: str, *, as_attachment: bool):
    job = manager.get(job_id)
    if job is None:
        return jsonify({"error": "No se encontró la conversión."}), 404
    if job.status != "finished" or job.file_path is None or not job.file_path.is_file():
        return jsonify({"error": "El archivo todavía no está listo."}), 409
    return send_file(
        job.file_path,
        mimetype="audio/mpeg",
        as_attachment=as_attachment,
        download_name=job.filename or job.file_path.name,
        conditional=True,
        max_age=0,
    )


def create_app(
    manager: JobManager | None = None, download_dir: str | Path | None = None
) -> Flask:
    """Crea la aplicación Flask.

    ``manager`` permite inyectar un ``JobManager`` propio (útil en pruebas).
    Si no se pasa, se usa la carpeta ``descargas/`` del proyecto o la indicada
    en la variable de entorno ``MUSICA_DOWNLOAD_DIR``.
    """
    app = Flask(__name__)
    if manager is None:
        base_dir = download_dir or os.environ.get("MUSICA_DOWNLOAD_DIR") or DEFAULT_DOWNLOAD_DIR
        manager = JobManager(base_dir)

    app.config["JOB_MANAGER"] = manager
    app.config["MAX_CONTENT_LENGTH"] = MAX_REQUEST_BYTES

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.post("/api/jobs")
    def create_job():
        payload = request.get_json(silent=True)
        url = payload.get("url") if isinstance(payload, dict) else None
        try:
            job = manager.create(url)
        except InvalidUrlError as exc:
            return jsonify({"error": str(exc)}), 400
        return jsonify(job.to_dict()), 202

    @app.get("/api/jobs")
    def list_jobs():
        return jsonify({"jobs": [job.to_dict() for job in manager.list()]})

    @app.get("/api/jobs/<job_id>")
    def get_job(job_id: str):
        job: Job | None = manager.get(job_id)
        if job is None:
            return jsonify({"error": "No se encontró la conversión."}), 404
        return jsonify(job.to_dict())

    @app.get("/api/jobs/<job_id>/file")
    def download_file(job_id: str):
        return _audio_response(manager, job_id, as_attachment=True)

    @app.get("/api/jobs/<job_id>/audio")
    def stream_audio(job_id: str):
        return _audio_response(manager, job_id, as_attachment=False)

    @app.errorhandler(413)
    def request_too_large(_error):
        return jsonify({"error": "La solicitud es demasiado grande."}), 413

    @app.errorhandler(404)
    def not_found(_error):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Recurso no encontrado."}), 404
        return render_template("index.html"), 404

    return app


def main() -> None:
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "5000"))
    try:
        app = create_app()
    except RuntimeError as exc:
        raise SystemExit(f"Error: {exc}") from exc

    manager: JobManager = app.config["JOB_MANAGER"]
    print()
    print("  YouTube a MP3")
    print(f"  Abre esta direccion en tu navegador: http://{host}:{port}")
    print(f"  Los MP3 se guardan en: {manager.download_dir}")
    print("  Pulsa Ctrl+C para detener la aplicacion.")
    print()
    app.run(host=host, port=port, debug=False, threaded=True)


if __name__ == "__main__":
    main()
