"""Núcleo del modelo de crecida (altura sobre el cauce conectada al río) para Asunción.

1. Terreno: Copernicus GLO-30 (DSM 30 m). Mínimo en ventanas de VENTANA_SUELO píxeles para acercarlo al suelo.
2. Cauce: agua del río Paraguay en aguas bajas (Sentinel-2 L2A, NDWI > 0,1).
3. HAND: terreno menos el nivel del cauce más cercano (perfil norte-sur suavizado).
4. Umbral de conexión: menor subida del río (m) con la que el agua llega a cada píxel por un camino continuo.
5. Escala: subida = altura en el Puerto de Asunción − S0. S0 se calibra con el borde del agua observado por
   Sentinel-2 en una fecha de crecida con altura conocida.
"""
from __future__ import annotations

import numpy as np
import rasterio
from rasterio.merge import merge
from rasterio.warp import Resampling, reproject, transform_bounds
from rasterio.windows import from_bounds
from scipy import ndimage as ndi

LIMITES = (-57.72, -25.40, -57.48, -25.10)          # oeste, sur, este, norte
S2_URL = "https://sentinel-cogs.s3.us-west-2.amazonaws.com/sentinel-s2-l2a-cogs/21/J/VN/{a}/{m}/{item}/{banda}.tif"
DEM_URL = "https://copernicus-dem-30m.s3.amazonaws.com/{t}/{t}.tif"
DEM_TESELAS = ["Copernicus_DSM_COG_10_S26_00_W058_00_DEM"]
NUBES = [0, 1, 3, 8, 9, 10]
PASO = 0.1
MAX_SUBIDA = 20.0


def dem(rutas=None):
    fuentes = [rasterio.open(r) for r in (rutas or [DEM_URL.format(t=t) for t in DEM_TESELAS])]
    mosaico, transf = merge(fuentes, bounds=LIMITES)
    return mosaico[0].astype("float32"), transf


def banda_s2(item, banda, forma, transf, metodo=Resampling.average):
    fecha = item.split("_")[2]
    url = S2_URL.format(a=fecha[:4], m=int(fecha[4:6]), item=item, banda=banda)
    with rasterio.open(url) as s:
        ventana = from_bounds(*transform_bounds("EPSG:4326", s.crs, *LIMITES), transform=s.transform)
        datos = s.read(1, window=ventana, boundless=True, fill_value=0).astype("float32")
        salida = np.zeros(forma, "float32")
        reproject(datos, salida, src_transform=s.window_transform(ventana), src_crs=s.crs, dst_transform=transf,
                  dst_crs="EPSG:4326", resampling=metodo, src_nodata=0, dst_nodata=0)
    return salida


def agua_s2(item, forma, transf, swir=False):
    """Índice de agua y máscara de píxeles válidos. NDWI (verde/NIR) o, con swir=True, MNDWI (verde/SWIR),
    que detecta mejor el agua turbia y somera de la planicie inundada."""
    verde = banda_s2(item, "B03", forma, transf)
    otra = banda_s2(item, "B11" if swir else "B08", forma, transf)
    scl = banda_s2(item, "SCL", forma, transf, Resampling.nearest)
    valido = (verde > 0) & (otra > 0) & ~np.isin(scl, NUBES)
    return (verde - otra) / (verde + otra + 1e-6), valido


def mayor(mascara):
    etiquetas, _ = ndi.label(mascara)
    tamanos = np.bincount(etiquetas.ravel()); tamanos[0] = 0
    return etiquetas == tamanos.argmax()


def nivel_cauce(z, cauce, bloque=60):
    filas, zc = np.where(cauce)[0], z[cauce]
    bordes = np.arange(0, z.shape[0] + bloque, bloque); niveles, centros = [], []
    for a, b in zip(bordes[:-1], bordes[1:]):
        m = (filas >= a) & (filas < b)
        if m.sum() > 30:
            niveles.append(np.percentile(zc[m], 20)); centros.append((a + b) / 2)
    niveles = np.maximum.accumulate(np.array(niveles)[::-1])[::-1]   # aguas arriba (norte) nunca más bajo
    por_fila = np.interp(np.arange(z.shape[0]), centros, niveles)
    _, (ir, _ic) = ndi.distance_transform_edt(~cauce, return_indices=True)
    return por_fila[ir]


def umbral_conexion(hand, cauce):
    umbral = np.full(hand.shape, np.inf, "float32"); umbral[cauce] = 0
    for t in np.arange(PASO, MAX_SUBIDA + PASO / 2, PASO):
        bajo = (hand <= t) | cauce
        etiquetas, _ = ndi.label(bajo)
        conectado = np.isin(etiquetas, np.unique(etiquetas[cauce]))
        umbral[conectado & np.isinf(umbral)] = round(t, 1)
    return umbral


def borde_agua(ndwi, valido, min_px=2000):
    agua = ndi.binary_opening((ndwi > 0) & valido)
    etiquetas, _ = ndi.label(agua); tamanos = np.bincount(etiquetas.ravel()); tamanos[0] = 0
    grande = np.isin(etiquetas, np.where(tamanos > min_px)[0])
    return grande & ~ndi.binary_erosion(grande) & ndi.binary_erosion(valido, iterations=2), agua


def calibrar(umbral, ndwi_c, val_c, altura):
    borde, agua_c = borde_agua(ndwi_c, val_c)
    subida_obs = float(np.median(umbral[borde & np.isfinite(umbral)]))
    sim = umbral <= subida_obs
    tp = int((sim & agua_c & val_c).sum()); fp = int((sim & ~agua_c & val_c).sum()); fn = int((~sim & agua_c & val_c).sum())
    return round(altura - subida_obs, 2), round(2 * tp / (2 * tp + fp + fn), 3), agua_c
