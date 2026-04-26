import os
from contextlib import contextmanager

import mysql.connector
from dotenv import load_dotenv

from logger import get_logger

load_dotenv()
log = get_logger(__name__)

DB_CONFIG = {
    "host": os.getenv("MYSQL_HOST", "127.0.0.1"),
    "port": int(os.getenv("MYSQL_PORT", "3306")),
    "user": os.getenv("MYSQL_USER", "root"),
    "password": os.getenv("MYSQL_PASSWORD", ""),
    "database": os.getenv("MYSQL_DATABASE", "quinta_avenida"),
    "charset": "utf8mb4",
}


@contextmanager
def get_connection():
    log.debug(
        "Conectando a MySQL %s:%s db=%s user=%s",
        DB_CONFIG["host"], DB_CONFIG["port"],
        DB_CONFIG["database"], DB_CONFIG["user"],
    )
    conn = mysql.connector.connect(**DB_CONFIG)
    try:
        yield conn
    finally:
        conn.close()
        log.debug("Conexion MySQL cerrada")


def init_schema():
    log.info("Inicializando esquema MySQL")
    cfg = {**DB_CONFIG}
    cfg.pop("database", None)
    here = os.path.dirname(os.path.abspath(__file__))
    schema_path = os.path.join(here, "schema.sql")
    log.debug("Leyendo schema desde %s", schema_path)
    with open(schema_path, "r", encoding="utf-8") as f:
        sql = f.read()
    statements = [s.strip() for s in sql.split(";") if s.strip()]
    log.debug("Ejecutando %d sentencias DDL", len(statements))
    conn = mysql.connector.connect(**cfg)
    try:
        cur = conn.cursor()
        for i, stmt in enumerate(statements, 1):
            log.debug("DDL [%d/%d]: %s...", i, len(statements), stmt[:60])
            cur.execute(stmt)
        conn.commit()
        cur.close()
        _migrate_columns(conn)
        log.info("Esquema listo (db=%s)", DB_CONFIG["database"])
    except mysql.connector.Error as e:
        log.error("Error inicializando esquema: %s", e)
        raise
    finally:
        conn.close()


def _migrate_columns(conn):
    """Agrega columnas nuevas a la tabla comercio si no existen."""
    cur = conn.cursor()
    db = DB_CONFIG["database"]
    nuevas = [
        ("fuente", "VARCHAR(20) DEFAULT 'osm'"),
        ("rating", "DECIMAL(3,1) NULL"),
        ("total_resenas", "INT NULL"),
        ("gmaps_id", "VARCHAR(128) NULL"),
    ]
    for col, ddl in nuevas:
        cur.execute(
            "SELECT COUNT(*) FROM information_schema.COLUMNS "
            "WHERE TABLE_SCHEMA=%s AND TABLE_NAME='comercio' AND COLUMN_NAME=%s",
            (db, col),
        )
        if cur.fetchone()[0] == 0:
            log.info("ALTER TABLE comercio ADD COLUMN %s %s", col, ddl)
            cur.execute(f"ALTER TABLE comercio ADD COLUMN {col} {ddl}")
    cur.execute(
        "SELECT COUNT(*) FROM information_schema.STATISTICS "
        "WHERE TABLE_SCHEMA=%s AND TABLE_NAME='comercio' AND INDEX_NAME='idx_fuente'",
        (db,),
    )
    if cur.fetchone()[0] == 0:
        log.info("CREATE INDEX idx_fuente")
        cur.execute("CREATE INDEX idx_fuente ON comercio (fuente)")
    conn.commit()
    cur.close()


def upsert_comercio(conn, c: dict) -> int:
    c.setdefault("fuente", "osm")
    c.setdefault("rating", None)
    c.setdefault("total_resenas", None)
    c.setdefault("gmaps_id", None)
    sql = """
    INSERT INTO comercio
      (osm_type, osm_id, nombre, categoria, subcategoria,
       direccion_osm, direccion_validada, latitud, longitud,
       telefono, sitio_web, horario,
       url_google_maps, url_foursquare, url_openstreetmap,
       fuente, rating, total_resenas, gmaps_id)
    VALUES (%(osm_type)s, %(osm_id)s, %(nombre)s, %(categoria)s, %(subcategoria)s,
            %(direccion_osm)s, %(direccion_validada)s, %(latitud)s, %(longitud)s,
            %(telefono)s, %(sitio_web)s, %(horario)s,
            %(url_google_maps)s, %(url_foursquare)s, %(url_openstreetmap)s,
            %(fuente)s, %(rating)s, %(total_resenas)s, %(gmaps_id)s)
    ON DUPLICATE KEY UPDATE
      nombre=VALUES(nombre), categoria=VALUES(categoria),
      subcategoria=VALUES(subcategoria),
      direccion_osm=VALUES(direccion_osm),
      direccion_validada=VALUES(direccion_validada),
      latitud=VALUES(latitud), longitud=VALUES(longitud),
      telefono=VALUES(telefono), sitio_web=VALUES(sitio_web),
      horario=VALUES(horario),
      url_google_maps=VALUES(url_google_maps),
      url_foursquare=VALUES(url_foursquare),
      url_openstreetmap=VALUES(url_openstreetmap),
      fuente=VALUES(fuente),
      rating=COALESCE(VALUES(rating), rating),
      total_resenas=COALESCE(VALUES(total_resenas), total_resenas),
      gmaps_id=COALESCE(VALUES(gmaps_id), gmaps_id)
    """
    cur = conn.cursor()
    cur.execute(sql, c)
    cur.execute(
        "SELECT id FROM comercio WHERE osm_type=%s AND osm_id=%s",
        (c["osm_type"], c["osm_id"]),
    )
    cid = cur.fetchone()[0]
    cur.close()
    log.debug(
        "Upsert comercio id=%d osm=%s/%s nombre=%r",
        cid, c["osm_type"], c["osm_id"], c["nombre"],
    )
    return cid
