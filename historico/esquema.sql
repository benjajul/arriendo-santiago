PRAGMA foreign_keys = ON;

CREATE TABLE vertical (
  vertical      TEXT PRIMARY KEY,           -- arriendos, autos, venta, terrenos, arriendos_v, vacaciones, bicicletas
  nombre        TEXT NOT NULL
);
CREATE TABLE fecha (
  fecha         TEXT PRIMARY KEY,           -- AAAA-MM-DD
  semana        TEXT NOT NULL,              -- lunes de la semana
  mes           TEXT NOT NULL,              -- AAAA-MM
  anio          INTEGER NOT NULL
);
CREATE TABLE corrida (
  fecha         TEXT NOT NULL REFERENCES fecha(fecha),
  vertical      TEXT NOT NULL REFERENCES vertical(vertical),
  portal        TEXT NOT NULL,
  ok            INTEGER NOT NULL,           -- 1 = el portal se leyó bien
  completa      INTEGER NOT NULL,           -- 1 = trajo ≥ 70 % de sus avisos habituales (cuenta para las bajas)
  avisos        INTEGER, con_ficha INTEGER, pedidos INTEGER, errores INTEGER, bloqueos INTEGER,
  uf            REAL,
  PRIMARY KEY (fecha, vertical, portal)
);
CREATE TABLE aviso (
  vertical      TEXT NOT NULL REFERENCES vertical(vertical),
  key           TEXT NOT NULL,              -- portal:id
  portal        TEXT NOT NULL,
  url           TEXT,
  titulo        TEXT,
  region        TEXT, comuna TEXT,
  tipo          TEXT,                       -- dormitorios (2D), carrocería, tipo de propiedad…
  segmento      TEXT,                       -- agrupación fina: dormitorios, marca + modelo…
  superficie_m2 REAL,
  lat REAL, lon REAL,
  alta          TEXT,                       -- primera observación
  ultima        TEXT,                       -- última observación
  baja          TEXT,                       -- primera corrida exitosa del portal sin el aviso (vacío = sigue)
  dias_publicado INTEGER,
  atributos     TEXT NOT NULL,              -- JSON con todas las columnas de avisos.csv.gz de la sección
  PRIMARY KEY (vertical, key)
);
CREATE TABLE observacion (
  fecha         TEXT NOT NULL REFERENCES fecha(fecha),
  vertical      TEXT NOT NULL,
  key           TEXT NOT NULL,
  precio        REAL,                       -- tal como lo publica (CLP o UF)
  moneda        TEXT,
  precio_clp    INTEGER,                    -- en pesos, con la UF de ese día
  extra         TEXT,                       -- JSON con las demás columnas (km, gastos comunes…)
  PRIMARY KEY (fecha, vertical, key),
  FOREIGN KEY (vertical, key) REFERENCES aviso(vertical, key)
);
CREATE TABLE version (                      -- cambios de características (antes → después)
  fecha TEXT NOT NULL, vertical TEXT NOT NULL, key TEXT NOT NULL,
  campo TEXT NOT NULL, antes TEXT, despues TEXT,
  PRIMARY KEY (fecha, vertical, key, campo)
);
CREATE TABLE serie_semanal (
  vertical TEXT, semana TEXT, nivel TEXT, region TEXT, comuna TEXT, tipo TEXT,
  portales TEXT,                            -- portales con avisos esa semana: compara semanas con los mismos
  avisos INTEGER, p25_clp INTEGER, mediana_clp INTEGER, p75_clp INTEGER, mediana_m2_clp INTEGER,
  altas INTEGER, bajas INTEGER,
  PRIMARY KEY (vertical, semana, nivel, region, comuna, tipo)
);
CREATE INDEX ix_obs_key ON observacion (vertical, key, fecha);
CREATE INDEX ix_aviso_lugar ON aviso (vertical, region, comuna, tipo);

-- Precio de cada observación con las características del aviso (punto de partida de casi todo)
CREATE VIEW v_observacion AS
SELECT o.fecha, f.semana, f.mes, o.vertical, o.key, a.portal, a.region, a.comuna, a.tipo, a.segmento,
       a.superficie_m2, o.precio, o.moneda, o.precio_clp,
       o.precio_clp / NULLIF(a.superficie_m2, 0) AS precio_m2_clp
FROM observacion o JOIN aviso a USING (vertical, key) JOIN fecha f USING (fecha);

-- Cambios de precio: cada vez que un aviso cambió de precio respecto de su observación anterior
CREATE VIEW v_cambio_precio AS
SELECT * FROM (
  SELECT vertical, key, fecha, precio_clp,
         LAG(precio_clp) OVER (PARTITION BY vertical, key ORDER BY fecha) AS precio_anterior
  FROM observacion WHERE precio_clp IS NOT NULL)
WHERE precio_anterior IS NOT NULL AND precio_clp <> precio_anterior;

-- Altas y bajas por semana
CREATE VIEW v_movimiento_semanal AS
SELECT vertical, semana, SUM(es_alta) AS altas, SUM(es_baja) AS bajas FROM (
  SELECT a.vertical, f.semana, 1 AS es_alta, 0 AS es_baja FROM aviso a JOIN fecha f ON f.fecha = a.alta
  UNION ALL
  SELECT a.vertical, f.semana, 0, 1 FROM aviso a JOIN fecha f ON f.fecha = a.baja)
GROUP BY vertical, semana;

-- Tiempo publicado de los avisos ya dados de baja (días entre alta y baja)
CREATE VIEW v_tiempo_publicado AS
SELECT vertical, region, comuna, tipo, COUNT(*) AS avisos, AVG(dias_publicado) AS dias_promedio
FROM aviso WHERE baja <> '' GROUP BY vertical, region, comuna, tipo;

-- Compatibilidad con las vistas anteriores
CREATE VIEW arriendos_cambios_precio AS
SELECT key, MIN(fecha) AS desde, MAX(fecha) AS hasta, MIN(precio_clp) AS precio_min, MAX(precio_clp) AS precio_max,
       COUNT(DISTINCT precio_clp) AS precios_distintos
FROM observacion WHERE vertical = 'arriendos' AND precio_clp IS NOT NULL
GROUP BY key HAVING precios_distintos > 1;
CREATE VIEW arriendos_semana AS
SELECT o.fecha, a.comuna, CAST(json_extract(o.extra, '$.bedrooms') AS INTEGER) AS dormitorios, a.portal,
       COUNT(*) AS avisos, AVG(o.precio_clp) AS precio_promedio,
       AVG(o.precio_clp / NULLIF(a.superficie_m2, 0)) AS precio_m2_promedio
FROM observacion o JOIN aviso a USING (vertical, key)
WHERE o.vertical = 'arriendos' AND o.precio_clp IS NOT NULL GROUP BY 1, 2, 3, 4;
CREATE VIEW autos_semana AS
SELECT o.fecha, json_extract(a.atributos, '$.brand') AS marca, json_extract(a.atributos, '$.model') AS modelo,
       json_extract(a.atributos, '$.year') AS anio, json_extract(a.atributos, '$.condition') AS estado,
       COUNT(*) AS avisos, AVG(o.precio_clp) AS precio_promedio, AVG(CAST(json_extract(o.extra, '$.km') AS REAL)) AS km_promedio
FROM observacion o JOIN aviso a USING (vertical, key)
WHERE o.vertical = 'autos' AND o.precio_clp IS NOT NULL GROUP BY 1, 2, 3, 4, 5;
