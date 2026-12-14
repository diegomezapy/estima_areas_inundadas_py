"""Genera los datos del sitio público (docs/datos/) para la simulación de crecida de Asunción.

Solo usa datos abiertos: Copernicus GLO-30, Sentinel-2 L2A (buckets públicos de AWS) y Overture Maps.

Uso (desde la raíz del repositorio):
  python procesamiento/descargar_overture.py           # -> procesamiento/cache/{edificios,divisiones}.parquet
  python procesamiento/construir_datos.py              # -> docs/datos/
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import shapely
from PIL import Image
from rasterio.warp import Resampling
from scipy import ndimage as ndi

import modelo as m

RAIZ = Path(__file__).resolve().parent.parent
CACHE = RAIZ / "procesamiento" / "cache"
SALIDA = RAIZ / "docs" / "datos"

VENTANA_SUELO = 3                                    # 90 m (mejor ajuste con el agua observada el 13-dic-2026)
S2_BAJO = ("S2B_21JVN_20241019_0_L2A", -1.07)        # bajante récord (DMH: -1,07 m el 19-oct-2024)
S2_CRECIDA = ("S2C_21JVN_20261213_0_L2A", 6.63)      # DMH: 6,63 m el 13-dic-2026, escena sin nubes
UMBRAL_MNDWI = -0.1                                  # agua observada en la planicie (incluye agua turbia somera)
ALTURA_MAX_PUNTOS = 11.0                             # guardar edificaciones alcanzadas hasta esta altura
ESCENARIOS = [
    {"altura_m": 4.20, "nombre": "Alerta", "nota": "Nivel de alerta (Hoy, 2-dic-2026: 4,25 m superó la alerta de 4,20 m)."},
    {"altura_m": 5.50, "nombre": "Alerta roja", "nota": "Umbral de alerta roja de la Municipalidad de Asunción (ABC Color, 6-dic-2026); alcanzado el 8-dic-2026."},
    {"altura_m": 6.63, "nombre": "13-dic-2026", "nota": "DMH, Puerto de Asunción. Fecha de la imagen Sentinel-2 usada para calibrar."},
    {"altura_m": 6.82, "nombre": "14-dic-2026", "nota": "DMH, Puerto de Asunción (ABC Color, 14-dic-2026).", "actual": True},
    {"altura_m": 8.00, "nombre": "8 m", "nota": "Escenario de planificación."},
    {"altura_m": 9.01, "nombre": "Récord 1983", "nota": "Máximo del 29-may-1983."},
    {"altura_m": 9.93, "nombre": "Crecida de 1905", "nota": "Máximo histórico registrado en Asunción."},
]


def calibrar_planicie(umbral, ndwi, valido, cauce, altura):
    """S0 que maximiza el F1 del agua observada fuera del cauce de aguas bajas."""
    agua = ndi.binary_opening((ndwi > UMBRAL_MNDWI) & valido)
    lab, _ = ndi.label(agua); t = np.bincount(lab.ravel()); t[0] = 0
    obs = np.isin(lab, np.where(t > 2000)[0])
    ev = ~ndi.binary_dilation(cauce, iterations=2) & valido
    mejor = (0, 0)
    for s in np.arange(0.2, 10, 0.05):
        sim = (umbral <= s) & ev; o = obs & ev
        tp = (sim & o).sum(); fp = (sim & ~o).sum(); fn = (~sim & o).sum()
        f1 = 2 * tp / (2 * tp + fp + fn)
        if f1 > mejor[0]:
            mejor = (f1, s)
    return round(altura - mejor[1], 2), round(float(mejor[0]), 3), obs


def color_s2(item, forma, transf, factor=3):
    alto, ancho = forma[0] * factor, forma[1] * factor
    t = transf * transf.scale(1 / factor, 1 / factor)
    rgb = np.stack([m.banda_s2(item, b, (alto, ancho), t, Resampling.bilinear) for b in ("B04", "B03", "B02")])
    img = (np.clip(rgb / 2000.0, 0, 1) ** (1 / 1.3) * 255).astype("uint8").transpose(1, 2, 0)
    return Image.fromarray(img)


def main():
    SALIDA.mkdir(parents=True, exist_ok=True)
    dem_local = sorted((CACHE / "dem").glob("*.tif"))
    z, transf = m.dem([str(p) for p in dem_local] or None)
    ndwi_b, val_b = m.agua_s2(S2_BAJO[0], z.shape, transf)
    cauce = m.mayor((ndwi_b > 0.1) & val_b)
    hand = ndi.minimum_filter(z, size=VENTANA_SUELO) - m.nivel_cauce(z, cauce)
    umbral = m.umbral_conexion(hand, cauce)
    ndwi_c, val_c = m.agua_s2(S2_CRECIDA[0], z.shape, transf, swir=True)
    s0, f1, obs = calibrar_planicie(umbral, ndwi_c, val_c, cauce, S2_CRECIDA[1])
    print("S0", s0, "F1 planicie", f1, flush=True)

    u = np.where(np.isfinite(umbral), np.clip(np.round(umbral / m.PASO), 0, 250), 255).astype("uint8")
    Image.fromarray(u, "L").save(SALIDA / "umbral.png")
    Image.fromarray(np.where(obs, 255, 0).astype("uint8"), "L").save(SALIDA / "agua_13dic.png")
    color_s2(S2_CRECIDA[0], z.shape, transf).save(SALIDA / "s2_13dic.jpg", quality=80)

    # Edificaciones (centroides) y unidades: barrio (neighborhood) o, si no hay, localidad
    tb = pq.read_table(CACHE / "edificios.parquet", columns=["geometry"])
    cent = shapely.centroid(shapely.from_wkb(tb.column("geometry").to_pylist()))
    xy = shapely.get_coordinates(cent)
    c, r = ~transf * (xy[:, 0], xy[:, 1])
    r, c = np.floor(r).astype(int), np.floor(c).astype(int)
    dentro = (r >= 0) & (c >= 0) & (r < u.shape[0]) & (c < u.shape[1])
    xy, r, c = xy[dentro], r[dentro], c[dentro]
    dm = u[r, c].astype(int)

    divs = pq.read_table(CACHE / "divisiones.parquet").to_pylist()
    caja = shapely.box(*m.LIMITES)
    unidad = np.full(len(xy), -1)
    unidades = []
    for nivel in ("neighborhood", "locality", "localadmin"):
        for d in divs:
            if d["subtype"] != nivel:
                continue
            g = shapely.make_valid(shapely.from_wkb(d["geometry"]))
            if not g.intersects(caja):
                continue
            libres = np.where(unidad < 0)[0]
            dentro_g = libres[shapely.contains_xy(g, xy[libres, 0], xy[libres, 1])]
            if len(dentro_g) == 0:
                continue
            hist = np.bincount(np.minimum(dm[dentro_g], 255), minlength=256)
            nombre = d["names"]["primary"]
            if nombre == "Clorinda":
                nombre = "Clorinda (Argentina)"
            elif nombre == "Asunción" and nivel == "locality":
                nombre = "Asunción (otras zonas)"
            previa = next((i for i, x in enumerate(unidades) if x["nombre"] == nombre), None)
            if previa is not None:                     # misma localidad en otro nivel (p. ej. Clorinda): sumar
                unidad[dentro_g] = previa
                x = unidades[previa]; x["total"] += int(len(dentro_g))
                for i, n in enumerate(hist[:251]):
                    if n:
                        x["umbrales"][str(i)] = x["umbrales"].get(str(i), 0) + int(n)
                continue
            k = len(unidades); unidad[dentro_g] = k
            gs = shapely.simplify(shapely.intersection(g, caja), 0.0002, preserve_topology=True)
            polis = list(gs.geoms) if gs.geom_type in ("MultiPolygon", "GeometryCollection") else [gs]
            unidades.append({
                "nombre": nombre, "tipo": "barrio" if nivel == "neighborhood" else "localidad",
                "total": int(len(dentro_g)),
                "umbrales": {str(i): int(n) for i, n in enumerate(hist[:251]) if n},
                "anillos": [[[round(x, 5), round(y, 5)] for x, y in p.exterior.coords] for p in polis if p.geom_type == "Polygon"],
            })
    otros = unidad < 0
    if otros.any():
        hist = np.bincount(np.minimum(dm[otros], 255), minlength=256)
        unidad[otros] = len(unidades)
        unidades.append({"nombre": "Otras zonas", "tipo": "otro", "total": int(otros.sum()),
                         "umbrales": {str(i): int(n) for i, n in enumerate(hist[:251]) if n}, "anillos": []})

    lim_dm = int(round((ALTURA_MAX_PUNTOS - s0) / m.PASO))
    sel = np.where(dm <= lim_dm)[0]
    sel = sel[np.argsort(dm[sel], kind="stable")]
    puntos = [[round(float(xy[i, 0]), 5), round(float(xy[i, 1]), 5), int(dm[i]), int(unidad[i])] for i in sel]

    indice = {
        "generado": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d"),
        "limites": list(m.LIMITES),
        "raster": {"umbral": "datos/umbral.png", "ancho": int(u.shape[1]), "alto": int(u.shape[0]), "paso_m": m.PASO, "sin_alcance": 255},
        "imagen": {"s2": "datos/s2_13dic.jpg", "agua": "datos/agua_13dic.png", "fecha": "2026-12-13", "altura_m": S2_CRECIDA[1]},
        "modelo": {"s0_m": s0, "f1": f1, "ventana_suelo_m": VENTANA_SUELO * 30, "rango_m": 1.0,
                   "cauce": f"Sentinel-2 {S2_BAJO[0][10:18]} ({S2_BAJO[1]} m)", "edificaciones_total": int(len(xy))},
        "escenarios": ESCENARIOS,
        "unidades": unidades,
        "puntos": {"campos": ["lon", "lat", "umbral_dm", "unidad"], "filas": puntos},
    }
    (SALIDA / "indice.json").write_text(json.dumps(indice, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print("unidades", len(unidades), "edificaciones", len(xy), "puntos", len(puntos))


if __name__ == "__main__":
    main()
