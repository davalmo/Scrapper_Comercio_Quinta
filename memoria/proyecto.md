# Memoria del proyecto Quinta Avenida Santa Marta

> Última actualización: 2026-04-25

## 1. Objetivo

Mapear todos los comercios ubicados sobre la **Carrera 5 / Quinta Avenida en Santa Marta**, guardar su ubicación geográfica (lat/lng) y datos de contacto en **MySQL**, y mostrarlos en un **mapa web interactivo**. En una segunda fase se extraerán reseñas para análisis.

## 2. Stack técnico definitivo

| Capa | Tecnología | Por qué |
|---|---|---|
| Backend | **Python 3.12 + Flask** | ETL + API + servir HTML en una sola app |
| Base de datos | **MySQL** (vía XAMPP) | Pedido explícito del usuario |
| Mapa | **Leaflet + tiles OSM** | Gratis, sin API key |
| Inventario | **Overpass API (OSM)** | Gratis, sin signup |
| Validación de dirección | **Nominatim (OSM)** | Gratis, sin key, límite 1 req/s |
| URLs Google/Foursquare | URL de búsqueda construida | No requiere API ni scraping |
| Scraper enriquecedor | **Playwright + Chromium headed** | Captura nombre, contacto, rating y reseñas-totales de Google Maps |
| Logging | `logging` stdlib + `RotatingFileHandler` | Archivos por módulo + uno compartido |

**Sin** Google Places API ni keys de pago. Se acepta scraping de Google Maps con Playwright (headed, locale es-CO, delays randomizados, pausa cada 25 lugares) sólo para enriquecer los registros que OSM no aporta.

## 3. Decisiones clave (cronología resumida)

1. **Cobertura geográfica**: Cra 5 entre **Calle 10 y Calle 22** (Centro Histórico de Santa Marta). Bbox configurable en `.env` y ya recalibrado al corredor real (`11.2402,-74.2114 → 11.2472,-74.2098`).
2. **Categorías incluidas**: **gastronomía, retail y servicios** (farmacias, bancos/cajeros, salud, fitness/spa, oficinas, etc.). **Alojamiento queda fuera** desde 2026-04-25 — Fase 1 es sólo comercio sobre la calle.
3. **Frontend**: Flask sirve API + HTML (decisión simple, mismo proceso). Filtros del mapa: gastronomía / retail / servicios.
4. **Scheduler**: por ahora **manual on-demand** (`python extract.py`, luego `python scrape_google.py`). Cuando esté estable se programará semanal vía Windows Task Scheduler.
5. **Fuentes de datos**:
   - Base: OSM/Overpass (gratis, sin key).
   - Enriquecimiento: scraping de Google Maps con Playwright en modo *headed* — sólo para campos que OSM no aporta (rating, total reseñas, contacto faltante, CID).
   - Curaduría manual: `infomapa/comercios_cra5_santa_marta_v3.json` con 42 comercios verificados a mano (URLs de Google Maps validadas) como conjunto de control.
   - Se mantiene descartada la Google Places API por costo.
6. **Reseñas (texto completo)**: siguen aplazadas a Fase 2. El scraper actual sólo guarda `rating` y `total_resenas` en `comercio`; la tabla `resena` permanece vacía.

## 4. Lo que NO existe (aclaración importante)

Ninguna plataforma pública (Google Maps, Foursquare, TripAdvisor) expone:

- Edad del reseñador
- Género
- Producto/servicio comprado (a menos que el reseñador lo escriba en el texto)
- Demografía en general

Esto **no se resuelve scrapeando más fuerte**. Simplemente no es información pública. En Fase 2 se discutirá si:

- Inferir género desde el nombre (~85% precisión).
- Usar un LLM (Claude/OpenAI) para extraer del **texto** edad/producto/motivo cuando el reseñador los menciona explícitamente.

## 5. Fase 1: ya construido

### Pipeline OSM (`extract.py`)

- Consulta Overpass dentro del bbox y trae:
  - `amenity` de gastronomía (`restaurant`, `cafe`, `bar`, `pub`, `fast_food`, `ice_cream`, `food_court`, `biergarten`).
  - `amenity` de servicios (`pharmacy`, `bank`, `atm`, `bureau_de_change`, `money_transfer`, `post_office`, `internet_cafe`, `marketplace`, `fuel`, `car_*`, `cinema`, `theatre`, `nightclub`, `casino`, `gambling`, `amusement_arcade`, `clinic`, `dentist`, `doctors`, `veterinary`).
  - `shop` (todo), `craft` (todo), `office` (todo).
  - `leisure` deportivo/bienestar (`fitness_centre`, `sports_centre`, `dance`, `escape_game`, `spa`).
- Para cada candidato valida que esté en la Cra 5 usando, en orden:
  1. Tag `addr:street` de OSM si existe.
  2. Filtro temprano de longitud (`-74.2114 ≤ lng ≤ -74.2098`) — descarta antes de llamar a Nominatim.
  3. **Reverse geocoding** con Nominatim como fallback (1 req/s).
- Hace upsert en MySQL con: nombre, categoría, subcategoría, dirección OSM, dirección validada, lat/lng, teléfono, sitio web, horario y URLs de Google Maps / Foursquare / OSM. Marca `fuente='osm'`.
- Categorías unificadas en BD: `gastronomia`, `retail`, `servicios`, `otro`.

### Scraper Google Maps (`scrape_google.py`)

- **Playwright headed** (Chromium visible) con anti-detección: locale `es-CO`, timezone `America/Bogota`, UA realista, viewport randomizado, override de `navigator.webdriver`.
- 20 queries por categoría (`restaurantes carrera 5 santa marta`, `panaderías ...`, `bancos ...`, etc.) lanzadas contra `google.com/maps/search/`.
- Scroll del feed hasta que se estabilice o aparezca "Has llegado al final".
- Por cada place: extrae nombre, lat/lng (de `/@lat,lng`), categoría textual, dirección, teléfono, web, rating (`X estrellas`), total de reseñas y CID (`!1s0x...`).
- **Dedup contra registros existentes**: para cada hit busca dentro de ±0.0006° y se queda con el mejor candidato si la similitud de nombre (`SequenceMatcher`) ≥ 0.65 y la distancia ≤ 40 m. Si match → MERGE rellenando sólo huecos; si no → INSERT con `fuente='gmaps'` y `osm_id` derivado del MD5 del CID.
- Anti-rate-limit: delays randomizados 5–15 s entre lugares, 8–18 s entre queries, **pausa larga 60–180 s cada 25 lugares**.

### Dataset curado (`infomapa/comercios_cra5_santa_marta_v3.json`)

- 42 comercios validados a mano (Cra 5 entre Calle 10 y 22).
- URLs de Google Maps verificadas. Fuentes: Booking, Tripadvisor, Tiendeo, Sucursales24, etc.
- Sirve como **conjunto de control** para evaluar cobertura de Overpass + scraper. Aún no está integrado al pipeline (lectura pendiente).

### API y mapa (`app.py` + `templates/index.html`)

- `GET /` → mapa Leaflet con filtros: **Restaurantes/Bares**, **Tiendas**, **Servicios**.
- `GET /api/comercios` → JSON con todos los comercios y los campos visibles del popup.

### Validación de Cra 5

Regex que matchea:
`carrera 5`, `cra 5`, `cr 5`, `kr 5`, `5 avenida`, `avenida 5`, `quinta avenida`, `5th avenue`.

### URLs construidas (sin API)

- **Google Maps**: `https://www.google.com/maps/search/?api=1&query=NOMBRE+SANTA+MARTA&center=lat,lng` (vía `extract.py`). El scraper guarda además la URL canónica con CID cuando la captura.
- **Foursquare**: `https://foursquare.com/explore?mode=url&near=Santa+Marta%2C+Colombia&q=NOMBRE`
- **OpenStreetMap**: `https://www.openstreetmap.org/{type}/{id}` (URL canónica real)

### Logging

- `logs/quinta.log` — todo el proyecto cronológico.
- `logs/extract.log`, `logs/db.log`, `logs/app.log`, `logs/scrape_google.log` — por módulo.
- Consola: nivel INFO o superior. Archivos: nivel DEBUG (todo).
- Rotación: 2 MB por archivo, 5 backups.

## 6. Fase 2: pendiente

### Reseñas con texto completo

`scrape_google.py` ya captura *agregados* (rating + total de reseñas) en la tabla `comercio`. Falta extraer las reseñas individuales:

- Extender `scrape_google.py` para abrir la pestaña de reseñas y paginar (o un script aparte `scrape_reviews.py`).
- Alternativa más estable: **Foursquare API oficial** (free tier con signup, sin tarjeta) → tips + ratings.
- Tabla `resena` ya está creada en el esquema (vacía por ahora) con campos:
  `autor`, `autor_foto_url`, `autor_total_resenas`, `autor_local_guide_nivel`, `rating`, `texto`, `idioma`, `fecha_resena`, `fuente`.

### Enriquecimiento con LLM (opcional)

Llamada única a Claude por reseña que devuelve JSON con:
- Sentimiento (positivo/negativo/neutro + score)
- Género inferido del nombre
- Edad si se menciona en el texto
- Producto/servicio mencionado
- Tipo de reseñador (turista/local) si hay pistas
- Motivo principal del rating
- Listas de aspectos positivos y negativos

Costo estimado: ~$2 USD/mes con Claude Haiku 4.5 (300 reseñas/semana).

### Tarea programada

Una vez estable, programar `extract.py` + `scrape_google.py` para correr semanalmente vía **Windows Task Scheduler** (no cron, esto es Windows). Se documentará el comando `schtasks /create ...` cuando llegue el momento.

## 7. Estructura del proyecto

```
quinta/
├── app.py                Flask: sirve mapa + /api/comercios
├── extract.py            ETL OSM/Overpass + Nominatim → MySQL
├── scrape_google.py      Scraper Playwright de Google Maps (enriquecimiento)
├── db.py                 Helpers MySQL: get_connection, init_schema, _migrate_columns, upsert
├── logger.py             Configuración central de logging
├── schema.sql            Tablas: comercio + resena
├── requirements.txt      Flask, mysql-connector-python, dotenv, requests, playwright
├── .env / .env.example   Configuración (BBOX recalibrado al corredor real)
├── .gitignore
├── logs/                 (vacío hasta ejecutar)
├── memoria/
│   └── proyecto.md       (este archivo)
├── infomapa/
│   └── comercios_cra5_santa_marta_v3.json   42 comercios curados a mano
├── templates/
│   └── index.html        Página del mapa (filtros: gastronomia / retail / servicios)
└── static/
    ├── css/style.css
    └── js/map.js         Leaflet + filtros por categoría + popups
```

## 8. Esquema MySQL

### `comercio`
- `id` PK, `osm_type`, `osm_id` (unique compuesta — para registros del scraper, `osm_type='gmaps'` y `osm_id` es MD5(CID) truncado a 12 hex)
- `nombre`, `categoria`, `subcategoria`
- `direccion_osm`, `direccion_validada` (de Nominatim o de Google Maps)
- `latitud`, `longitud` (DECIMAL 10,7)
- `telefono`, `sitio_web`, `horario`
- `url_google_maps`, `url_foursquare`, `url_openstreetmap`
- **`fuente`** VARCHAR(20) DEFAULT `'osm'` — `'osm'` o `'gmaps'`. Indexada.
- **`rating`** DECIMAL(3,1) NULL — rating de Google Maps.
- **`total_resenas`** INT NULL — total de reseñas reportado por Google.
- **`gmaps_id`** VARCHAR(128) NULL — CID de Google (`0x...:0x...`).
- `fecha_actualizacion`

> `db._migrate_columns()` agrega `fuente`, `rating`, `total_resenas`, `gmaps_id` y el índice `idx_fuente` vía `ALTER TABLE` si la BD ya existía sin ellos.

### `resena` (vacía hasta Fase 2)
- `id`, `comercio_id` FK
- `fuente` (google/foursquare)
- `autor`, `autor_foto_url`, `autor_total_resenas`, `autor_local_guide_nivel`
- `rating`, `texto`, `idioma`, `fecha_resena`, `fecha_extraccion`

## 9. Cómo correrlo (cuando estén los prerequisitos)

### Prerequisitos

1. **Python 3.12** desde https://www.python.org/downloads/ — marcar "Add to PATH".
2. **XAMPP** desde https://www.apachefriends.org/ — encender módulo MySQL.

### Comandos

```powershell
cd C:\Users\David\Desktop\quinta
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m playwright install chromium     # solo la primera vez (para scrape_google.py)
copy .env.example .env
python extract.py            # 1) poblar MySQL desde OSM (5-10 min, Nominatim 1 req/s)
python scrape_google.py      # 2) enriquecer con Google Maps (Chromium visible, lento por diseño)
python app.py                # 3) mapa en http://127.0.0.1:5000
```

Mientras corre `extract.py` o `scrape_google.py`, se puede seguir el progreso con:

```powershell
Get-Content logs\quinta.log -Wait -Tail 30
```

## 10. Configuración (`.env`)

```
MYSQL_HOST=127.0.0.1
MYSQL_PORT=3306
MYSQL_USER=root
MYSQL_PASSWORD=
MYSQL_DATABASE=quinta_avenida

# Bounding box Cra 5 - Centro Historico Santa Marta (Cl 10 a Cl 22)
# Formato: south, west, north, east
BBOX_SOUTH=11.2402
BBOX_WEST=-74.2114
BBOX_NORTH=11.2472
BBOX_EAST=-74.2098
```

Por defecto, los valores de XAMPP funcionan sin cambios.

## 11. Cosas pendientes / a verificar

- [ ] Usuario instala Python 3.12.
- [ ] Usuario instala XAMPP y enciende MySQL.
- [ ] Primer run de `extract.py` para ver cuántos comercios devuelve realmente el bbox recalibrado.
- [ ] Primer run de `scrape_google.py` (Chromium se abre visible — no cerrar la ventana).
- [ ] Comparar resultados contra `infomapa/comercios_cra5_santa_marta_v3.json` (42 comercios curados) para medir cobertura real.
- [ ] Decidir si integrar el JSON curado al pipeline como tercera fuente (`fuente='manual'`).
- [ ] Ajustar bbox si trae poco (ampliar) o mucho ruido (reducir).
- [ ] Fase 2: extender el scraper a reseñas individuales (popular tabla `resena`) + enriquecimiento con LLM.
- [ ] Programar tarea semanal vía Windows Task Scheduler.

## 12. Limitaciones conocidas

- **Cobertura OSM en Santa Marta**: depende de cuán bien mapeada está la zona en OpenStreetMap. Algunos negocios pequeños no estarán; por eso se complementa con `scrape_google.py`.
- **Validación Cra 5**: la regex puede dar falsos positivos si una dirección es "Calle 5" en vez de "Cra 5". El código matchea explícitamente "Carrera 5" / "Cra 5" / variantes; "Calle 5" NO matchea.
- **URLs construidas por `extract.py`**: las URLs de Google y Foursquare son de **búsqueda**, no permalinks al lugar exacto. El usuario hace click y aterriza en una búsqueda con el nombre; tiene que escoger el resultado correcto. Para el subconjunto que pasa por `scrape_google.py`, la URL guardada sí es la canónica de Google con CID.
- **Fragilidad del scraper**: los selectores CSS de Google Maps (`button.DkEaL`, `div[role="feed"]`, etc.) pueden romperse cuando Google rediseñe la UI. Hay que monitorear `logs/scrape_google.log` y ajustar selectores. Además, viola los ToS de Google — no escalar el ritmo ni desactivar las pausas.
