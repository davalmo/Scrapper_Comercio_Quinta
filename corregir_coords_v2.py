"""
corregir_coords_v2.py — Recalcula las longitudes del dataset v2 a partir de
anclas verificadas a mano por el usuario.

Cómo usarlo:
  1. Abrir Google Maps, buscar 2 o 3 negocios bien identificables del dataset
     (ver lista sugerida más abajo). Click derecho sobre el punto → copiar
     lat,lng.
  2. Pegar esas coords en el dict ANCLAS de abajo, con la forma  id: (lat, lng).
  3. Ejecutar:  python corregir_coords_v2.py

Con 2 anclas se ajusta una recta exacta; con 3+ se hace mínimos cuadrados.
Las latitudes del dataset se preservan (parecen razonables); solo se reescriben
las longitudes.

Salida:
  - data/comercios_cra5_santa_marta_v2_corregido.json (dataset completo)
  - data/coordenadas_v2_corregidas.json (id + nombre + lat/lng nuevas)
  - mapa_v2/data.js (regenerado para que el mapa use el dataset corregido)

Sugerencias de negocios fáciles de encontrar en Google Maps:
  id  7 — Restaurante La Única (Cra 5 # 12-05)         [norte]
  id 17 — Masaya Santa Marta hostel (esquina Cl 14)    [norte-medio]
  id 22 — Calzado Spring Step (esquina Cl 17)          [medio]
  id 32 — Éxito Santa Marta Centro (Cra 5 # 19-20)     [sur]
  id 41 — La Rebaja Edif Fuente Azul (Cra 5 # 21-40)   [sur extremo]
"""

import json
from pathlib import Path

ROOT   = Path(__file__).parent
SRC    = ROOT / "data" / "comercios_cra5_santa_marta_v2.json"
DST    = ROOT / "data" / "comercios_cra5_santa_marta_v2_corregido.json"
COORDS = ROOT / "data" / "coordenadas_v2_corregidas.json"
JS     = ROOT / "mapa_v2" / "data.js"

# ------------------------------------------------------------------
# PEGAR AQUÍ las coords reales (lat, lng) tomadas de Google Maps.
# Necesito mínimo 2 puntos; con 3 el ajuste es más robusto.
# ------------------------------------------------------------------
ANCLAS: dict[int, tuple[float, float]] = {
    7:  (11.245524185564284, -74.21020168528),       # Restaurante La Única
    17: (11.244579927683938, -74.21054217129182),    # Masaya Santa Marta
    22: (11.243102466320002, -74.21054915179823),    # Calzado Spring Step
    32: (11.241999092662388, -74.21061914158865),    # Éxito Santa Marta Centro
}


def ajustar_recta(puntos: list[tuple[float, float]]) -> tuple[float, float]:
    """Devuelve (a, b) tal que lng ≈ a + b · lat (mínimos cuadrados)."""
    n = len(puntos)
    sx  = sum(p[0] for p in puntos)
    sy  = sum(p[1] for p in puntos)
    sxx = sum(p[0] * p[0] for p in puntos)
    sxy = sum(p[0] * p[1] for p in puntos)
    denom = n * sxx - sx * sx
    if abs(denom) < 1e-15:
        raise SystemExit("Las anclas tienen latitudes casi iguales; no puedo ajustar.")
    b = (n * sxy - sx * sy) / denom
    a = (sy - b * sx) / n
    return a, b


def main() -> None:
    if len(ANCLAS) < 2:
        raise SystemExit(
            "Faltan anclas. Editá el dict ANCLAS en este script con al menos\n"
            "2 entradas {id: (lat, lng)} sacadas de Google Maps. Ver la lista\n"
            "sugerida en el docstring."
        )

    with SRC.open(encoding="utf-8") as f:
        data = json.load(f)

    por_id = {c["id"]: c for c in data["comercios"]}
    desconocidos = [i for i in ANCLAS if i not in por_id]
    if desconocidos:
        raise SystemExit(f"IDs no encontrados en el dataset: {desconocidos}")

    puntos = list(ANCLAS.values())
    a, b = ajustar_recta(puntos)
    print(f"Recta ajustada con {len(puntos)} anclas:  lng = {a:.6f} + ({b:+.6f}) · lat")

    METROS_LNG = 109_000  # 1° lng a lat 11° ≈ 109 km

    cambios: list[tuple[int, str, float, float, float]] = []
    for c in data["comercios"]:
        if c["id"] in ANCLAS:
            lat_real, lng_real = ANCLAS[c["id"]]
            c["latitud"]  = round(lat_real, 6)
            c["longitud"] = round(lng_real, 6)
            continue
        lng_old = c["longitud"]
        lng_new = round(a + b * c["latitud"], 6)
        delta_m = abs(lng_new - lng_old) * METROS_LNG
        cambios.append((c["id"], c["nombre"], lng_old, lng_new, delta_m))
        c["longitud"] = lng_new

    data["metadata"]["coords_corregidas"] = (
        f"Longitudes recalculadas por ajuste lineal (mínimos cuadrados) sobre "
        f"{len(ANCLAS)} anclas verificadas manualmente: ids "
        + ", ".join(str(i) for i in sorted(ANCLAS))
        + ". Latitudes preservadas, salvo en las anclas (sobreescritas con las "
        "coords reales)."
    )

    DST.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    JS.write_text(
        "window.DATA = " + json.dumps(data, ensure_ascii=False, indent=2) + ";\n",
        encoding="utf-8",
    )
    solo_coords = {
        "fuente": str(DST.relative_to(ROOT)).replace("\\", "/"),
        "metodo": data["metadata"]["coords_corregidas"],
        "anclas": {str(i): list(ANCLAS[i]) for i in sorted(ANCLAS)},
        "total":  len(data["comercios"]),
        "negocios": [
            {"id": c["id"], "nombre": c["nombre"], "direccion": c["direccion"],
             "latitud": c["latitud"], "longitud": c["longitud"]}
            for c in data["comercios"]
        ],
    }
    COORDS.write_text(json.dumps(solo_coords, ensure_ascii=False, indent=2),
                      encoding="utf-8")

    if cambios:
        deltas = [d[4] for d in cambios]
        print(f"\nComercios corregidos:    {len(cambios)}")
        print(f"Desplazamiento promedio: {sum(deltas)/len(deltas):5.1f} m")
        print(f"Desplazamiento máximo:   {max(deltas):5.1f} m")
        print(f"Desplazamiento mínimo:   {min(deltas):5.1f} m")
        print("\nTop 5 desplazamientos:")
        for cid, nombre, _, _, dm in sorted(cambios, key=lambda x: -x[4])[:5]:
            print(f"  id {cid:>2}  {dm:5.1f} m  {nombre[:55]}")

    print(f"\nDataset corregido: {DST.relative_to(ROOT)}")
    print(f"Solo coordenadas:  {COORDS.relative_to(ROOT)}")
    print(f"Mapa actualizado:  {JS.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
