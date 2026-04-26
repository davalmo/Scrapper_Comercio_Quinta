"""Scraper de Google Maps para comercios sobre la Cra 5 (Santa Marta).

- Headed Chromium (ventana visible) para reducir detección.
- Locale es-CO, timezone America/Bogota, user-agent realista.
- Delays randomizados entre acciones, lugares y queries.
- Pausa larga aleatoria cada 25 lugares.
- Dedup contra registros existentes (OSM + Google) por proximidad + similitud de nombre.

Uso:
    python scrape_google.py
"""
import hashlib
import math
import os
import random
import re
import time
from difflib import SequenceMatcher
from urllib.parse import quote_plus

from dotenv import load_dotenv
from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

from db import get_connection, init_schema, upsert_comercio
from logger import get_logger

load_dotenv()
log = get_logger(__name__)

BBOX = (
    float(os.getenv("BBOX_SOUTH", "11.2402")),
    float(os.getenv("BBOX_WEST", "-74.2114")),
    float(os.getenv("BBOX_NORTH", "11.2472")),
    float(os.getenv("BBOX_EAST", "-74.2098")),
)
CENTER_LAT = (BBOX[0] + BBOX[2]) / 2
CENTER_LNG = (BBOX[1] + BBOX[3]) / 2

CATEGORIES = [
    ("restaurantes carrera 5 santa marta", "gastronomia", "restaurant"),
    ("cafés carrera 5 santa marta", "gastronomia", "cafe"),
    ("bares carrera 5 santa marta", "gastronomia", "bar"),
    ("heladerías carrera 5 santa marta", "gastronomia", "ice_cream"),
    ("comida rápida carrera 5 santa marta", "gastronomia", "fast_food"),
    ("panaderías carrera 5 santa marta", "retail", "bakery"),
    ("tiendas carrera 5 santa marta", "retail", ""),
    ("supermercados carrera 5 santa marta", "retail", "supermarket"),
    ("ropa carrera 5 santa marta", "retail", "clothes"),
    ("zapaterías carrera 5 santa marta", "retail", "shoes"),
    ("artesanías carrera 5 santa marta", "retail", "gift"),
    ("electrodomésticos carrera 5 santa marta", "retail", "electronics"),
    ("librerías carrera 5 santa marta", "retail", "books"),
    ("ópticas carrera 5 santa marta", "retail", "optician"),
    ("peluquerías carrera 5 santa marta", "retail", "hairdresser"),
    ("farmacias carrera 5 santa marta", "servicios", "pharmacy"),
    ("droguerías carrera 5 santa marta", "servicios", "pharmacy"),
    ("bancos carrera 5 santa marta", "servicios", "bank"),
    ("cajeros carrera 5 santa marta", "servicios", "atm"),
    ("comercios carrera 5 santa marta", "otro", ""),
]

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
)


def rsleep(lo, hi):
    t = random.uniform(lo, hi)
    log.debug("  sleep %.1fs", t)
    time.sleep(t)


def haversine_m(la1, lo1, la2, lo2):
    R = 6371000
    p1, p2 = math.radians(la1), math.radians(la2)
    dp = math.radians(la2 - la1)
    dl = math.radians(lo2 - lo1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(math.sqrt(a))


def name_sim(a, b):
    return SequenceMatcher(None, a.lower().strip(), b.lower().strip()).ratio()


def find_existing(conn, name, lat, lng, max_m=40, min_sim=0.65):
    cur = conn.cursor()
    cur.execute(
        "SELECT id, nombre, latitud, longitud FROM comercio "
        "WHERE latitud BETWEEN %s AND %s AND longitud BETWEEN %s AND %s",
        (lat - 0.0006, lat + 0.0006, lng - 0.0006, lng + 0.0006),
    )
    rows = cur.fetchall()
    cur.close()
    best = (None, 0.0)
    for cid, ex_name, ex_lat, ex_lng in rows:
        if haversine_m(lat, lng, float(ex_lat), float(ex_lng)) > max_m:
            continue
        s = name_sim(name, ex_name)
        if s >= min_sim and s > best[1]:
            best = (cid, s)
    return best[0]


def parse_latlng(url):
    m = re.search(r"/@(-?\d+\.\d+),(-?\d+\.\d+),", url)
    return (float(m.group(1)), float(m.group(2))) if m else (None, None)


def parse_cid(url):
    m = re.search(r"!1s(0x[0-9a-fA-F]+:0x[0-9a-fA-F]+)", url)
    return m.group(1) if m else None


def in_bbox(lat, lng):
    s, w, n, e = BBOX
    return s <= lat <= n and w <= lng <= e


def safe_text(loc, timeout=2000):
    try:
        return loc.first.inner_text(timeout=timeout).strip()
    except Exception:
        return ""


def safe_attr(loc, attr, timeout=2000):
    try:
        return loc.first.get_attribute(attr, timeout=timeout) or ""
    except Exception:
        return ""


def scrape_query(page, query):
    log.info("--- query: %r ---", query)
    url = (
        f"https://www.google.com/maps/search/{quote_plus(query)}"
        f"/@{CENTER_LAT},{CENTER_LNG},17z?hl=es&gl=co"
    )
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=45000)
    except PWTimeout:
        log.warning("  timeout cargando query %r", query)
        return []

    rsleep(3, 5)

    for sel in ['button:has-text("Aceptar todo")',
                'button:has-text("Acepto")',
                'button[aria-label*="Aceptar"]']:
        try:
            page.locator(sel).first.click(timeout=2000)
            rsleep(1, 2)
            break
        except Exception:
            pass

    try:
        page.wait_for_selector('div[role="feed"]', timeout=12000)
    except PWTimeout:
        log.warning("  feed no aparecio para %r", query)
        return []

    feed = page.locator('div[role="feed"]')
    last_count = 0
    stable = 0
    for i in range(20):
        try:
            feed.evaluate("(el) => el.scrollBy(0, 1200)")
        except Exception:
            break
        rsleep(1.5, 3.0)
        try:
            count = page.locator('a[href*="/maps/place/"]').count()
        except Exception:
            count = last_count
        if count == last_count:
            stable += 1
            if stable >= 3:
                log.info("  feed estable en %d resultados", count)
                break
        else:
            stable = 0
        last_count = count
        if page.locator('text=Has llegado al final').count() > 0:
            log.info("  fin de lista alcanzado en scroll %d", i + 1)
            break

    hrefs = page.locator('a[href*="/maps/place/"]').evaluate_all(
        "els => Array.from(new Set(els.map(e => e.href)))"
    )
    log.info("  %d lugares", len(hrefs))
    return hrefs


def scrape_place(page, href):
    try:
        page.goto(href, wait_until="domcontentloaded", timeout=45000)
    except PWTimeout:
        log.warning("    timeout en place")
        return None
    rsleep(2.5, 4.5)

    name = safe_text(page.locator("h1"), timeout=6000)
    if not name:
        return None

    cur_url = page.url
    lat, lng = parse_latlng(cur_url)
    if lat is None:
        return None

    cat_text = safe_text(page.locator("button.DkEaL"))
    address = safe_text(page.locator('button[data-item-id="address"]'))
    phone = safe_text(page.locator('button[data-item-id^="phone"]'))
    website = safe_attr(page.locator('a[data-item-id="authority"]'), "href")
    horario = ""

    rating = None
    try:
        aria = safe_attr(page.locator('div[role="img"][aria-label*="estrellas"]'), "aria-label")
        m = re.search(r"(\d+[,.]?\d*)\s*estrellas", aria or "")
        if m:
            rating = float(m.group(1).replace(",", "."))
    except Exception:
        pass

    total_resenas = None
    try:
        for sel in ['button[aria-label*="reseñas"]', 'button[jsaction*="reviewChart"]']:
            txt = safe_text(page.locator(sel))
            if txt:
                m = re.search(r"([\d.,]+)", txt)
                if m:
                    total_resenas = int(m.group(1).replace(".", "").replace(",", ""))
                    break
    except Exception:
        pass

    return {
        "name": name,
        "lat": lat,
        "lng": lng,
        "category_text": cat_text,
        "address": address,
        "phone": phone,
        "website": website,
        "horario": horario,
        "rating": rating,
        "total_resenas": total_resenas,
        "cid": parse_cid(cur_url),
        "url": cur_url,
    }


def categorize(cat_text, default_cat, default_sub):
    t = (cat_text or "").lower()
    if any(k in t for k in ["restaurante", "café", "cafetería", "bar ", "pub", "comida",
                            "pizzería", "sushi", "heladería", "hamburguesería",
                            "cervecería", "taquería"]):
        return ("gastronomia", cat_text or default_sub)
    if any(k in t for k in ["banco", "cajero", "caja", "cooperativa de ahorro"]):
        return ("servicios", cat_text or default_sub)
    if any(k in t for k in ["farmacia", "droguer", "consultorio", "clínica",
                            "dentista", "médico", "óptica"]):
        return ("servicios", cat_text or default_sub)
    if any(k in t for k in ["teatro", "cine", "discoteca", "gimnasio"]):
        return ("servicios", cat_text or default_sub)
    if any(k in t for k in ["tienda", "almacén", "boutique", "supermercado", "minimarket",
                            "mini market", "panadería", "ropa", "zapato", "calzado",
                            "joyería", "papelería", "librería", "peluquer", "barber",
                            "ferretería", "mueble", "artesan", "regalo", "electrodom"]):
        return ("retail", cat_text or default_sub)
    return (default_cat, cat_text or default_sub)


def insert_or_merge(conn, data, default_cat, default_sub):
    name = data["name"]
    lat, lng = data["lat"], data["lng"]
    cat, sub = categorize(data["category_text"], default_cat, default_sub)

    existing = find_existing(conn, name, lat, lng)
    if existing:
        cur = conn.cursor()
        cur.execute(
            """UPDATE comercio SET
                telefono = COALESCE(NULLIF(telefono,''), %s),
                sitio_web = COALESCE(NULLIF(sitio_web,''), %s),
                direccion_validada = COALESCE(NULLIF(direccion_validada,''), %s),
                rating = COALESCE(%s, rating),
                total_resenas = COALESCE(%s, total_resenas),
                gmaps_id = COALESCE(gmaps_id, %s),
                url_google_maps = %s
               WHERE id = %s""",
            (data["phone"], data["website"], data["address"],
             data["rating"], data["total_resenas"],
             data["cid"], data["url"], existing),
        )
        conn.commit()
        cur.close()
        log.info("    MERGE id=%d <- %s", existing, name)
        return "merged"

    seed = data["cid"] or f"{name}|{lat:.6f}|{lng:.6f}"
    osm_id = int(hashlib.md5(seed.encode("utf-8")).hexdigest()[:12], 16)
    row = {
        "osm_type": "gmaps",
        "osm_id": osm_id,
        "nombre": name,
        "categoria": cat,
        "subcategoria": sub,
        "direccion_osm": "",
        "direccion_validada": data["address"],
        "latitud": lat,
        "longitud": lng,
        "telefono": data["phone"],
        "sitio_web": data["website"],
        "horario": data["horario"],
        "url_google_maps": data["url"],
        "url_foursquare": (
            f"https://foursquare.com/explore?mode=url&near=Santa+Marta%2C+Colombia"
            f"&q={quote_plus(name)}"
        ),
        "url_openstreetmap": "",
        "fuente": "gmaps",
        "rating": data["rating"],
        "total_resenas": data["total_resenas"],
        "gmaps_id": data["cid"],
    }
    cid = upsert_comercio(conn, row)
    conn.commit()
    log.info("    NEW id=%d %s", cid, name)
    return "new"


def main():
    log.info("=== INICIO scrape_google.py ===")
    log.info("Bbox: %s   Center: %.5f,%.5f", BBOX, CENTER_LAT, CENTER_LNG)
    init_schema()

    new = merged = skipped = 0
    place_count = 0
    seen = set()

    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            headless=False,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-default-browser-check",
            ],
        )
        context = browser.new_context(
            locale="es-CO",
            timezone_id="America/Bogota",
            user_agent=UA,
            viewport={
                "width": random.choice([1280, 1366, 1440, 1600]),
                "height": random.choice([720, 800, 900]),
            },
        )
        context.add_init_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"
        )
        page = context.new_page()

        for query, default_cat, default_sub in CATEGORIES:
            try:
                hrefs = scrape_query(page, query)
            except Exception as e:
                log.exception("error en query %r: %s", query, e)
                continue

            for href in hrefs:
                if href in seen:
                    continue
                seen.add(href)

                try:
                    data = scrape_place(page, href)
                except Exception as e:
                    log.exception("    error place %s", href[:80])
                    continue

                if not data:
                    skipped += 1
                    continue

                if not in_bbox(data["lat"], data["lng"]):
                    skipped += 1
                    log.warning("    fuera de bbox: %s", data["name"])
                    continue

                try:
                    with get_connection() as conn:
                        result = insert_or_merge(conn, data, default_cat, default_sub)
                    if result == "new":
                        new += 1
                    else:
                        merged += 1
                except Exception:
                    log.exception("    error guardando")

                place_count += 1
                rsleep(5, 15)

                if place_count % 25 == 0:
                    pause = random.uniform(60, 180)
                    log.info("*** PAUSA LARGA %.0fs tras %d lugares ***", pause, place_count)
                    time.sleep(pause)

            rsleep(8, 18)

        browser.close()

    log.info(
        "=== FIN: %d nuevos, %d merge, %d saltados (total places visitados=%d) ===",
        new, merged, skipped, place_count,
    )


if __name__ == "__main__":
    main()
