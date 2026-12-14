# ¿Hasta dónde llega el río? · Simulador de crecida del río Paraguay en Asunción

Sitio público: **https://diegomezapy.github.io/estima_areas_inundadas_py/**

Mapa abierto para que cualquier persona vea qué zonas de Asunción y alrededores (Lambaré, Mariano Roque
Alonso, Limpio, Villa Hayes, Chaco'i, Nanawa, Clorinda) quedarían bajo agua según la altura del río Paraguay
en la escala del Puerto de Asunción.

- Deslizador de altura de 3,5 a 10,5 m y escenarios de referencia (alerta 4,20 m; alerta roja 5,50 m;
  13 y 14 de diciembre de 2026; récord de 1983; crecida de 1905).
- Cantidad de edificaciones con el terreno por debajo del agua, con margen de ±1 m, por barrio o localidad.
- Tocando el mapa (o con "Mi ubicación") se ve desde qué altura del río se inunda ese punto.
- Fondo de calles (OpenStreetMap) o imagen Sentinel-2 del 13-dic-2026 con el agua vista por satélite.
- El enlace guarda la altura y la vista: `?h=8&v=-25.31,-57.66,15&fondo=s2`.

## Es una simulación, no un pronóstico

No es un modelo hidráulico: no considera la Costanera, defensas, terraplenes, bombeos, desagües ni lluvia.
El terreno (2011–2015) tiene error vertical de 1 a 3 m. Ante una emergencia, seguir a la SEN, la DMH y la
municipalidad, y llamar al 911.

## Método

1. Terreno Copernicus GLO-30 (30 m) con el mínimo en ventanas de 90 m para quitar parte de techos y árboles.
2. Cauce: agua en la bajante récord (Sentinel-2, 19-oct-2024, −1,07 m).
3. Umbral de conexión: menor subida del río con la que el agua llega a cada píxel por un camino continuo.
4. Calibración: S0 (altura de escala que equivale a subida 0) se elige maximizando la coincidencia (F1) con
   el agua vista fuera del cauce por Sentinel-2 el 13-dic-2026 (MNDWI > −0,1), cuando el río marcaba 6,63 m.
   Resultado: S0 = 3,53 m, F1 = 0,72.
5. Edificaciones: centroides de las huellas de Overture Maps (release 2026-11-18), asignados a barrios
   (Asunción) o localidades.

## Regenerar los datos

```bash
pip install -r procesamiento/requirements.txt
cd procesamiento
python descargar_overture.py     # edificaciones y divisiones -> cache/
python construir_datos.py        # -> ../docs/datos/
```

No hace falta ninguna clave: el terreno y Sentinel-2 se leen de los buckets públicos de AWS. Para cambiar
los escenarios, editar `ESCENARIOS` en `procesamiento/construir_datos.py`.

## Sitio

`docs/` es un sitio estático (HTML + JS + Leaflet incluido en `docs/vendor/`), publicado con GitHub Pages
desde la carpeta `docs/`. Para probarlo localmente: `cd docs && python -m http.server`.

## Fuentes y licencias

- Terreno: Copernicus GLO-30 © DLR e.V. 2010-2014 y © Airbus 2014-2018, provisto bajo el programa Copernicus.
- Imágenes: Sentinel-2 L2A, Copernicus (datos modificados).
- Edificaciones y barrios: Overture Maps Foundation (ODbL / CDLA-Permissive-2.0).
- Mapa base: © colaboradores de OpenStreetMap.
- Alturas del río: DMH, según ABC Color, Hoy y la Municipalidad de Asunción (diciembre de 2026).
- Leaflet © Volodymyr Agafonkin (BSD-2-Clause).
