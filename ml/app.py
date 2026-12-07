import hmac
import os
from datetime import datetime, timedelta, timezone
from threading import Lock, Thread
from time import sleep
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from flask import Flask, jsonify, request
from pymongo.errors import PyMongoError

from models import InsufficientData, train
from storage import RESULTS, SOURCES, connect

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 8192
training = Lock()
token = os.getenv("SENTINEL_AI_TOKEN", "")


@app.before_request
def authenticate():
    if token and not hmac.compare_digest(
        request.headers.get("X-Sentinel-AI-Token", "").encode(), token.encode()
    ):
        return jsonify(error="Solicitud sin autorización."), 401


@app.errorhandler(PyMongoError)
def database_error(_error):
    return jsonify(error="MongoDB no está disponible para el servicio de IA."), 503


@app.get("/health")
def health():
    client, _ = connect()
    with client:
        client.admin.command("ping")
    return jsonify(status="ok")


@app.route("/models/<source>/<kind>", methods=["GET", "POST"])
def model(source, kind):
    if source not in SOURCES or kind not in ("forecast", "anomalies"):
        return jsonify(error="Origen o modelo inválido."), 404
    payload = request.get_json(silent=True) if request.method == "POST" else request.args
    zone = payload.get("timezone") if hasattr(payload, "get") else None
    try:
        if not isinstance(zone, str) or len(zone) > 100:
            raise ValueError
        ZoneInfo(zone)
    except (ValueError, ZoneInfoNotFoundError):
        return jsonify(error="Zona horaria inválida."), 400

    key = f"{source}:{kind}:{zone}:simple-v1"
    client, db = connect()
    with client:
        if request.method == "GET":
            saved = db[RESULTS].find_one({"_id": key}, {"_id": 0})
            if saved is None:
                return jsonify(error="Entrena este modelo para el origen y la zona seleccionados."), 404
            return jsonify(saved)
        if not training.acquire(blocking=False):
            return jsonify(error="Ya hay un entrenamiento en curso. Intenta de nuevo al terminar."), 409
        try:
            selection = {}
            if source == "real":
                selection["timestamp"] = {"$gte": datetime.now(timezone.utc) - timedelta(days=365)}
            cursor = db[SOURCES[source]].find(selection, {"_id": 0, "timestamp": 1, "rfidUid": 1,
                                                        "granted": 1, "message": 1})
            rows = list(cursor.limit(250_001))
            if len(rows) > 250_000:
                return jsonify(error="El origen supera el límite de 250 000 registros por entrenamiento."), 422
            result = train(rows, zone, kind)
            db[RESULTS].replace_one({"_id": key}, {"_id": key, **result}, upsert=True)
            return jsonify(result)
        except InsufficientData as exc:
            return jsonify(error=str(exc)), 422
        finally:
            training.release()


def stop_with_java(pid):
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        kernel.WaitForSingleObject.restype = wintypes.DWORD
        kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        handle = kernel.OpenProcess(0x00100000, False, pid)
        if handle:
            kernel.WaitForSingleObject(handle, 0xFFFFFFFF)
            kernel.CloseHandle(handle)
        os._exit(0)

    while True:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            os._exit(0)
        sleep(1)


if __name__ == "__main__":
    parent = os.getenv("SENTINEL_JAVA_PARENT_PID")
    if parent:
        Thread(target=stop_with_java, args=(int(parent),), daemon=True).start()
    app.run(host="127.0.0.1", port=int(os.getenv("SENTINEL_AI_PORT", "5001")))
