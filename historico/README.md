# Histórico de avisos

Base de datos acumulativa con lo que el scraper ve en cada corrida, para analizar
cómo cambian los precios, la oferta por comuna, los tipos de departamento o de auto,
y cuánto duran publicados los avisos.

- **Primer registro:** arriendos del **7 de diciembre de 2026** (32.257 avisos de
  Portal Inmobiliario, Yapo y Chilepropiedades).
- **Autos:** la carpeta `autos/` se llena con la primera corrida del scraper de autos.
- **Se actualiza solo:** cada vez que el scraper publica datos (GitHub Actions o
  `actualizar_datos.bat`), registra el día en esta carpeta y la sube a GitHub.

## Estructura

```
historico/
  arriendos/
    avisos.csv.gz                          una fila por aviso visto alguna vez
    observaciones/2026/2026-12-07.csv.gz   una fila por aviso visto ese día
    corridas.csv                           una fila por portal y corrida
  autos/                                   misma estructura
  historico.sqlite                         (opcional, se arma en tu computador; no se sube)
```

Es un esquema de estrella simple:

- `avisos` describe **qué es** cada aviso: comuna, m², dormitorios, terraza, marca, año…
  Guarda la última versión conocida y no borra los avisos dados de baja.
- `observaciones` dice **qué precio tenía y cuándo se vio**. Se une con `avisos` por `key`.
- `corridas` dice **qué se leyó** cada día: avisos por portal, fichas leídas, bloqueos
  y la UF usada. Sirve para no confundir "el portal falló" con "bajó la oferta".

Todo es CSV comprimido con gzip, en UTF-8. Se abre con Excel, pandas, R o SQLite.
Booleanos: `1` = sí, `0` = el aviso dice que no, vacío = no lo informa.

## Diccionario

**arriendos/avisos.csv.gz**

| Columna | Qué es |
|---|---|
| `key` | identificador único `portal:id` (une con observaciones) |
| `source`, `url`, `title` | portal, link al aviso original y título |
| `comuna`, `address`, `lat`, `lon` | ubicación |
| `bedrooms`, `bathrooms`, `area_useful_m2`, `area_total_m2`, `floor` | dormitorios, baños, m² útiles y totales, piso |
| `parking`, `storage`, `terrace`, `washer_connection`, `fridge`, `furnished`, `pets_allowed` | estacionamiento, bodega, terraza, conexión de lavadora, refrigerador, amoblado, mascotas |
| `heating`, `kitchen_type`, `stove_type`, `orientation` | tipo de calefacción, cocina y encimera, orientación |
| `elevator`, `pool`, `gym`, `concierge`, `bbq`, `laundry` | equipamiento del edificio |
| `direct_owner`, `publisher`, `project_units` | trato directo, quién publica, unidades del proyecto |
| `metro_station`, `metro_dist_m` | estación más cercana y distancia en metros (línea recta) |
| `fingerprint` | marca de duplicado: avisos con la misma huella son el mismo depto en varios portales |
| `first_seen`, `last_seen` | primera y última fecha en que se vio publicado |

**arriendos/observaciones/AAAA/AAAA-MM-DD.csv.gz**

| Columna | Qué es |
|---|---|
| `fecha`, `key` | día de la corrida y aviso |
| `source`, `comuna`, `bedrooms` | copiados para analizar sin unir tablas |
| `price`, `currency` | precio tal como lo publica el aviso (CLP o UF) |
| `price_clp` | precio en pesos (los avisos en UF, con la UF de ese día) |
| `common_expenses_clp` | gastos comunes informados |

**autos/** usa la misma lógica (desde el 14-dic-2026 `avisos` guarda también
`body_original`, `body_status` y `body_source` de la clasificación de carrocería). `avisos` trae marca, modelo, versión, año, estado,
carrocería, combustible, transmisión, tracción, motor, vendedor, región, historia
(único dueño, mantenciones, choques) y condiciones de venta. `observaciones` trae
`km`, `price_clp`, `price_max_clp` (catálogos 0 km) y `ref_price`, la mediana de autos
parecidos ese día.

**corridas.csv**: `fecha`, `portal`, `ok`, `avisos`, `con_ficha`, `pedidos`, `errores`, `bloqueos`, `uf`.

## Cómo analizar

En la carpeta del proyecto (con el Python del proyecto):

```bat
python -m scraper.historico resumen      :: cuántos avisos y qué fechas hay
python -m scraper.historico sqlite       :: arma historico\historico.sqlite con todo
```

`historico.sqlite` trae las tablas `arriendos_avisos`, `arriendos_observaciones`,
`arriendos_corridas` (y las de autos), más tres vistas listas:

- `arriendos_semana`: avisos, precio promedio y precio por m² por fecha, comuna,
  dormitorios y portal.
- `arriendos_cambios_precio`: avisos que cambiaron de precio, con su mínimo y máximo.
- `autos_semana`: avisos, precio y km promedio por fecha, marca, modelo, año y estado.

Ejemplos (con DB Browser for SQLite, DBeaver, o `sqlite3` en Python):

```sql
-- Evolución del arriendo promedio de 2 dormitorios en Ñuñoa
SELECT fecha, SUM(avisos) AS avisos, ROUND(SUM(precio_promedio*avisos)/SUM(avisos)) AS precio
FROM arriendos_semana WHERE comuna='Ñuñoa' AND dormitorios='2' GROUP BY fecha;

-- Cuántas semanas dura publicado un aviso, por comuna
SELECT comuna, AVG(julianday(last_seen)-julianday(first_seen))/7 AS semanas
FROM arriendos_avisos GROUP BY comuna ORDER BY semanas DESC;

-- Avisos que bajaron de precio
SELECT a.comuna, a.url, c.precio_max, c.precio_min
FROM arriendos_cambios_precio c JOIN arriendos_avisos a USING (key)
ORDER BY (c.precio_max - c.precio_min) DESC LIMIT 50;
```

Con pandas:

```python
import pandas as pd, glob
obs = pd.concat(pd.read_csv(f) for f in glob.glob("historico/arriendos/observaciones/*/*.csv.gz"))
avisos = pd.read_csv("historico/arriendos/avisos.csv.gz")
df = obs.merge(avisos, on="key", suffixes=("", "_aviso"))
df.groupby(["fecha", "comuna"]).price_clp.median().unstack()
```

## Cuidados al comparar semanas

- Revisa `corridas.csv` antes de leer una baja de oferta: si un portal falló o fue
  bloqueado ese día, sus avisos no tienen observación esa semana.
- El primer registro tiene pocas fichas leídas (piso, terraza, coordenadas…). Esos
  datos se van completando en `avisos` a medida que el scraper lee más fichas.
- Los precios en UF se pasan a pesos con la UF de cada día. Para comparar sin el
  efecto de la UF, usa `price` y `currency`.
- Para comparar portales sin contar dos veces el mismo depto, usa `fingerprint`.
