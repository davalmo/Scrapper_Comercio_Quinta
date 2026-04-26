import time

from flask import Flask, jsonify, render_template, request

from db import get_connection
from logger import get_logger

log = get_logger(__name__)
app = Flask(__name__)


@app.before_request
def _log_request():
    request._t0 = time.time()
    log.info("%s %s", request.method, request.path)


@app.after_request
def _log_response(response):
    elapsed = (time.time() - getattr(request, "_t0", time.time())) * 1000
    log.info("  -> %s en %.0f ms", response.status_code, elapsed)
    return response


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/comercios")
def api_comercios():
    with get_connection() as conn:
        cur = conn.cursor(dictionary=True)
        cur.execute(
            """SELECT id, nombre, categoria, subcategoria,
                      direccion_validada AS direccion,
                      latitud, longitud,
                      telefono, sitio_web, horario,
                      url_google_maps, url_foursquare, url_openstreetmap
               FROM comercio
               ORDER BY nombre"""
        )
        rows = cur.fetchall()
        for r in rows:
            r["latitud"] = float(r["latitud"])
            r["longitud"] = float(r["longitud"])
        cur.close()
    log.debug("api/comercios devolvio %d filas", len(rows))
    return jsonify(rows)


if __name__ == "__main__":
    log.info("=== Flask arrancando en http://127.0.0.1:5000 ===")
    app.run(host="127.0.0.1", port=5000, debug=True)
