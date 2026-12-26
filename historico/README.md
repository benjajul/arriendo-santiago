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
    versiones.csv.gz                       cambios de características de un aviso (antes → después)
  autos/                                   misma estructura (y una carpeta por cada sección nueva)
  series/semanal.csv                       serie semanal lista para Excel: mediana, cuartiles, altas y bajas
  esquema.sql                              esquema de la base de análisis
  historico.sqlite                         (se arma en tu computador; no se sube)
```

### Arquitectura (desde el 25-dic-2026)

Dos capas, para que el acumulado nunca dependa de un programa en particular:

1. **Capa de registro (fuente de verdad)**: los CSV comprimidos de arriba, en GitHub.
   Solo se agregan datos: nada se borra, registrar dos veces el mismo día no duplica,
   y si GitHub y tu computador registran el mismo día se juntan por aviso. Git guarda
   además cada versión de cada archivo.
2. **Capa de análisis**: `historico.sqlite`, que se rehace desde los CSV en segundos
   (`python -m scraper.historico sqlite`). Tiene tipos reales, claves primarias y
   foráneas e índices, y **un solo modelo para todas las secciones**:

| Tabla | Una fila por | Qué guarda |
|---|---|---|
| `vertical` | sección | arriendos, autos, venta, terrenos, arriendos_v, vacaciones |
| `fecha` | día | semana (lunes), mes y año, para agrupar |
| `corrida` | fecha + sección + portal | si se leyó bien (`ok`) y si fue **completa** (≥ 70 % de sus avisos habituales) |
| `aviso` | sección + aviso | columnas comunes (región, comuna, tipo, segmento, m², coordenadas), **alta, última vez visto, baja y días publicado**, y todas las columnas de la sección en `atributos` (JSON) |
| `observacion` | fecha + sección + aviso | precio publicado, moneda y precio en pesos ese día; lo demás en `extra` (JSON) |
| `version` | fecha + aviso + campo | cambios de características (ej. pasó de "con terraza" a "sin terraza") |
| `serie_semanal` | sección + semana + grupo | lo mismo que `series/semanal.csv` |

Vistas listas: `v_observacion` (precio con las características del aviso),
`v_cambio_precio` (cada cambio respecto de la observación anterior),
`v_movimiento_semanal` (altas y bajas por semana), `v_tiempo_publicado` (días hasta
la baja, por comuna y tipo), y las anteriores `arriendos_semana`,
`arriendos_cambios_precio` y `autos_semana`.

**Bajas sin falsos positivos.** Un aviso se da de baja en la primera corrida *completa*
de su portal en que ya no aparece. Si el portal falló, se leyó solo una parte (por
tiempo máximo o bloqueo) o se lee por muestra (Chileautos), no se cuentan bajas. Así,
la lectura parcial de Yapo del 13-dic (4.569 de ~12.000 avisos) no aparece como miles
de avisos retirados.

**Secciones nuevas.** Basta agregar su entrada en `DATASETS` y `NUCLEO`
(`scraper/historico.py`): las tablas, vistas y series se arman solas.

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

Ejemplos (con DB Browser for SQLite, DBeaver, o `sqlite3` en Python):

```sql
-- Mediana semanal del arriendo de 2 dormitorios en Ñuñoa (con los portales de cada semana)
SELECT semana, portales, avisos, mediana_clp, mediana_m2_clp, altas
FROM serie_semanal WHERE vertical='arriendos' AND comuna='Ñuñoa' AND tipo='2D' ORDER BY semana;

-- Días que dura publicado un aviso, por comuna
SELECT comuna, avisos, ROUND(dias_promedio, 1) FROM v_tiempo_publicado
WHERE vertical='arriendos' ORDER BY avisos DESC;

-- Avisos que bajaron de precio, con cuánto
SELECT a.comuna, a.url, c.fecha, c.precio_anterior, c.precio_clp
FROM v_cambio_precio c JOIN aviso a USING (vertical, key)
WHERE c.precio_clp < c.precio_anterior ORDER BY c.precio_anterior - c.precio_clp DESC LIMIT 50;

-- Un atributo cualquiera de la sección (JSON)
SELECT json_extract(atributos, '$.terrace') AS terraza, COUNT(*) FROM aviso
WHERE vertical='arriendos' GROUP BY 1;
```

Sin programar: `series/semanal.csv` se abre directo en Excel. Niveles `total`, `comuna`
y `comuna_tipo` (dormitorios en arriendos, carrocería en autos); grupos de 5 avisos o más.

Con pandas:

```python
import pandas as pd, glob
obs = pd.concat(pd.read_csv(f) for f in glob.glob("historico/arriendos/observaciones/*/*.csv.gz"))
avisos = pd.read_csv("historico/arriendos/avisos.csv.gz")
df = obs.merge(avisos, on="key", suffixes=("", "_aviso"))
df.groupby(["fecha", "comuna"]).price_clp.median().unstack()
```

## Cuidados al comparar semanas

- Compara semanas con los **mismos portales** (columna `portales` de la serie):
  hoy GitHub lee Chilepropiedades todas las semanas, pero Portal Inmobiliario y Yapo
  solo cuando corre `actualizar_datos.bat` en tu computador.
- Revisa `corrida.completa` antes de leer una baja de oferta.
- El primer registro tiene pocas fichas leídas (piso, terraza, coordenadas…). Esos
  datos se van completando en `avisos` a medida que el scraper lee más fichas.
- Los precios en UF se pasan a pesos con la UF de cada día. Para comparar sin el
  efecto de la UF, usa `price` y `currency`.
- Para comparar portales sin contar dos veces el mismo depto, usa `fingerprint`.
