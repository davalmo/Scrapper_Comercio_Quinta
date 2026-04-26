"""Fase 1: extrae comercios de la Cra 5 (Santa Marta) usando solo OSM + Nominatim.

Uso:
    python extract.py
"""
import os
import re
import time
from urllib.parse import quote_plus

import requests
from dotenv import load_dotenv

from db import get_connection, init_schema, upsert_comercio
from logger import get_logger

load_dotenv()
log = get_logger(__name__)

BBOX = (
    float(os.getenv("BBOX_SOUTH", "11.238")),
    float(os.getenv("BBOX_WEST", "-74.2160")),
    float(os.getenv("BBOX_NORTH", "11.250")),
    float(os.getenv("BBOX_EAST", "-74.2125")),
)

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
NOMINATIM_URL = "https://nominatim.openstreetmap.org/reverse"
USER_AGENT = "QuintaAvenidaSantaMarta/1.0 (proyecto personal)"

GASTRO = {"restaurant", "cafe", "bar", "pub", "fast_food", "ice_cream", "food_court", "biergarten"}
SERVICIOS_AMENITY = {
    "pharmacy", "bank", "atm", "bureau_de_change", "money_transfer",
    "post_office", "internet_cafe", "marketplace", "fuel",
    "car_rental", "car_wash", "car_repair",
    "cinema", "theatre", "nightclub", "casino", "gambling", "amusement_arcade",
    "clinic", "dentist", "doctors", "veterinary",
}
SERVICIOS_LEISURE = {"fitness_centre", "sports_centre", "dance", "escape_game", "spa"}

OVERPASS_QUERY = """
[out:json][timeout:60];
(
  node["amenity"~"^(restaurant|cafe|bar|pub|fast_food|ice_cream|food_court|biergarten|pharmacy|bank|atm|bureau_de_change|money_transfer|post_office|internet_cafe|marketplace|fuel|car_rental|car_wash|car_repair|cinema|theatre|nightclub|casino|gambling|amusement_arcade|clinic|dentist|doctors|veterinary)$"]({s},{w},{n},{e});
  way["amenity"~"^(restaurant|cafe|bar|pub|fast_food|ice_cream|food_court|biergarten|pharmacy|bank|atm|bureau_de_change|money_transfer|post_office|internet_cafe|marketplace|fuel|car_rental|car_wash|car_repair|cinema|theatre|nightclub|casino|gambling|amusement_arcade|clinic|dentist|doctors|veterinary)$"]({s},{w},{n},{e});
  node["shop"]({s},{w},{n},{e});
  way["shop"]({s},{w},{n},{e});
  node["office"]({s},{w},{n},{e});
  way["office"]({s},{w},{n},{e});
  node["craft"]({s},{w},{n},{e});
  way["craft"]({s},{w},{n},{e});
  node["leisure"~"^(fitness_centre|sports_centre|dance|escape_game|spa)$"]({s},{w},{n},{e});
  way["leisure"~"^(fitness_centre|sports_centre|dance|escape_game|spa)$"]({s},{w},{n},{e});
);
out center tags;
"""

CRA5_REGEX = re.compile(
    r"(carrera\s*5\b|cra\.?\s*5\b|cr\.?\s*5\b|kr\.?\s*5\b|"
    r"5\s*avenida|avenida\s*5|quinta\s*avenida|5th\s*avenue)",
    re.IGNORECASE,
)

CRA5_LNG_MIN = -74.2114
CRA5_LNG_MAX = -74.2098


def overpass_candidates() -> list:
    s, w, n, e = BBOX
    q = OVERPASS_QUERY.format(s=s, w=w, n=n, e=e)
    log.info("POST Overpass bbox=(%s,%s,%s,%s)", s, w, n, e)
    t0 = time.time()
    r = requests.post(
        OVERPASS_URL,
        data={"data": q},
        headers={"User-Agent": USER_AGENT},
        timeout=120,
    )
    r.raise_for_status()
    elements = r.json().get("elements", [])
    log.info(
        "Overpass respondio en %.1fs: %d elementos brutos",
        time.time() - t0, len(elements),
    )
    out = []
    for el in elements:
        tags = el.get("tags", {})
        name = tags.get("name")
        if not name:
            continue
        if el["type"] == "node":
            lat, lng = el.get("lat"), el.get("lon")
        else:
            c = el.get("center") or {}
            lat, lng = c.get("lat"), c.get("lon")
        if lat is None or lng is None:
            continue
        cat, sub = _classify(tags)
        out.append({
            "osm_type": el["type"],
            "osm_id": el["id"],
            "nombre": name,
            "categoria": cat,
            "subcategoria": sub,
            "direccion_osm": _osm_address(tags),
            "addr_street_osm": tags.get("addr:street", ""),
            "latitud": lat,
            "longitud": lng,
            "telefono": tags.get("phone") or tags.get("contact:phone"),
            "sitio_web": tags.get("website") or tags.get("contact:website"),
            "horario": tags.get("opening_hours"),
        })
    log.info("%d candidatos con nombre y coordenadas", len(out))
    return out


def _classify(tags: dict):
    a = tags.get("amenity")
    if a in GASTRO:
        return ("gastronomia", a)
    if a in SERVICIOS_AMENITY:
        return ("servicios", a)
    if "shop" in tags:
        return ("retail", tags["shop"])
    if "craft" in tags:
        return ("retail", tags["craft"])
    if "office" in tags:
        return ("servicios", tags["office"])
    if tags.get("leisure") in SERVICIOS_LEISURE:
        return ("servicios", tags["leisure"])
    return ("otro", "")


def _osm_address(tags: dict) -> str:
    parts = [
        tags.get("addr:street", ""),
        tags.get("addr:housenumber", ""),
        tags.get("addr:city", ""),
    ]
    return ", ".join(p for p in parts if p)


def nominatim_reverse(lat: float, lng: float) -> dict | None:
    """Reverse geocoding gratis. Limite 1 req/seg segun ToS de Nominatim."""
    log.debug("Nominatim reverse lat=%s lng=%s", lat, lng)
    params = {
        "lat": lat,
        "lon": lng,
        "format": "jsonv2",
        "addressdetails": 1,
        "accept-language": "es",
    }
    r = requests.get(
        NOMINATIM_URL,
        params=params,
        headers={"User-Agent": USER_AGENT},
        timeout=30,
    )
    r.raise_for_status()
    data = r.json()
    log.debug(
        "Nominatim ok: road=%r display_name=%r",
        (data.get("address") or {}).get("road"),
        (data.get("display_name") or "")[:80],
    )
    return data


def is_on_cra5(addr_street_osm: str, nominatim_data: dict | None) -> bool:
    if addr_street_osm and CRA5_REGEX.search(addr_street_osm):
        return True
    if not nominatim_data:
        return False
    candidates = [
        nominatim_data.get("display_name", ""),
        (nominatim_data.get("address") or {}).get("road", ""),
    ]
    return any(c and CRA5_REGEX.search(c) for c in candidates)


def build_google_maps_url(nombre: str, lat: float, lng: float) -> str:
    q = quote_plus(f"{nombre} Santa Marta")
    return f"https://www.google.com/maps/search/?api=1&query={q}&center={lat},{lng}"


def build_foursquare_url(nombre: str) -> str:
    q = quote_plus(nombre)
    return f"https://foursquare.com/explore?mode=url&near=Santa+Marta%2C+Colombia&q={q}"


def build_osm_url(osm_type: str, osm_id: int) -> str:
    return f"https://www.openstreetmap.org/{osm_type}/{osm_id}"


def run():
    log.info("=== INICIO extract.py ===")
    log.info("Bbox configurado: south=%s west=%s north=%s east=%s", *BBOX)

    init_schema()

    candidates = overpass_candidates()

    matched = 0
    skipped_no_cra5 = 0
    errors = 0

    with get_connection() as conn:
        for i, cand in enumerate(candidates, 1):
            log.info(
                "[%d/%d] %s (%s/%s)",
                i, len(candidates), cand["nombre"],
                cand["categoria"], cand["subcategoria"],
            )
            try:
                addr_street = cand.get("addr_street_osm", "")
                nom_data = None
                if addr_street and CRA5_REGEX.search(addr_street):
                    log.debug("  addr:street OSM ya indica Cra 5: %r", addr_street)
                elif not (CRA5_LNG_MIN <= cand["longitud"] <= CRA5_LNG_MAX):
                    skipped_no_cra5 += 1
                    log.warning(
                        "  descartado: lng=%s fuera del corredor Cra 5",
                        cand["longitud"],
                    )
                    continue
                else:
                    log.debug(
                        "  addr:street OSM no concluyente (%r), consultando Nominatim",
                        addr_street,
                    )
                    nom_data = nominatim_reverse(cand["latitud"], cand["longitud"])
                    time.sleep(1.05)  # Nominatim: 1 req/seg

                if not is_on_cra5(addr_street, nom_data):
                    skipped_no_cra5 += 1
                    log.warning("  descartado: no esta en Cra 5")
                    continue

                direccion_validada = ""
                if nom_data:
                    direccion_validada = nom_data.get("display_name", "")
                elif addr_street:
                    direccion_validada = cand["direccion_osm"]

                row = {
                    "osm_type": cand["osm_type"],
                    "osm_id": cand["osm_id"],
                    "nombre": cand["nombre"],
                    "categoria": cand["categoria"],
                    "subcategoria": cand["subcategoria"],
                    "direccion_osm": cand["direccion_osm"],
                    "direccion_validada": direccion_validada,
                    "latitud": cand["latitud"],
                    "longitud": cand["longitud"],
                    "telefono": cand.get("telefono"),
                    "sitio_web": cand.get("sitio_web"),
                    "horario": cand.get("horario"),
                    "url_google_maps": build_google_maps_url(
                        cand["nombre"], cand["latitud"], cand["longitud"]
                    ),
                    "url_foursquare": build_foursquare_url(cand["nombre"]),
                    "url_openstreetmap": build_osm_url(
                        cand["osm_type"], cand["osm_id"]
                    ),
                }
                cid = upsert_comercio(conn, row)
                conn.commit()
                matched += 1
                log.info("  guardado id=%d", cid)
            except requests.HTTPError as e:
                errors += 1
                log.error("  HTTP error: %s", e)
            except Exception as e:
                errors += 1
                log.exception("  error inesperado: %s", e)

    log.info(
        "=== FIN extract.py: %d guardados, %d descartados, %d errores ===",
        matched, skipped_no_cra5, errors,
    )


if __name__ == "__main__":
    run()
