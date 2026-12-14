"""Descarga edificaciones y divisiones de Overture Maps dentro de la zona de estudio (sin credenciales)."""
from pathlib import Path

import pyarrow.compute as pc
import pyarrow.dataset as ds
import pyarrow.fs as fs
import pyarrow.parquet as pq

from modelo import LIMITES

RELEASE = "2026-11-18.0"
CACHE = Path(__file__).resolve().parent / "cache"


def bajar(s3, tema, tipo, columnas, destino):
    o, s, e, n = LIMITES
    d = ds.dataset(f"overturemaps-us-west-2/release/{RELEASE}/theme={tema}/type={tipo}/", filesystem=s3, format="parquet")
    f = (pc.field("bbox", "xmin") < e) & (pc.field("bbox", "xmax") > o) & (pc.field("bbox", "ymin") < n) & (pc.field("bbox", "ymax") > s)
    tabla = d.to_table(columns=columnas, filter=f)
    pq.write_table(tabla, destino)
    print(destino.name, tabla.num_rows)


if __name__ == "__main__":
    CACHE.mkdir(exist_ok=True)
    s3 = fs.S3FileSystem(anonymous=True, region="us-west-2")
    bajar(s3, "divisions", "division_area", ["id", "names", "subtype", "class", "geometry"], CACHE / "divisiones.parquet")
    bajar(s3, "buildings", "building", ["id", "geometry"], CACHE / "edificios.parquet")
