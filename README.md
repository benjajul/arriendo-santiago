# 🏠 Arriendo Santiago

Página: **https://benjajul.github.io/arriendo-santiago/** (después de la primera publicación)

Buscador de arriendos del Gran Santiago que junta avisos de varios portales, extrae
los datos que importan (dormitorios, m², piso, terraza, lavadora, calefacción,
refrigerador, cocina…) y los muestra en una página estática en **GitHub Pages**.
El scraping corre **una vez por semana** con GitHub Actions.

```
GitHub Actions (lunes 05:17)          GitHub Pages (docs/)
┌──────────────────────────┐          ┌──────────────────────────┐
│ scraper/run.py           │  commit  │ index.html + app.js      │
│  ├─ portalinmobiliario   │ ───────► │  lee data/listings.json  │
│  ├─ yapo                 │  docs/   │  filtros, lista y mapa   │
│  └─ (toctoc, …)          │  data/   │  todo en el navegador    │
└──────────────────────────┘          └──────────────────────────┘
```

---

## 1. Estrategia

### 1.1 Fuentes

Revisé el `robots.txt` y el HTML real de cada portal (diciembre 2026). Solo se leen las páginas que el portal permite.

| Portal | Avisos en la RM | Qué se lee | Estado |
|---|---|---|---|
| **Portal Inmobiliario** | ~17.000 | Listados por comuna (`/arriendo/departamento/<comuna>-metropolitana`, paginación `_Desde_`) y fichas `…-_JM`, que es lo que su robots.txt permite. Tiene un máximo de 42 páginas por búsqueda, por eso se busca comuna por comuna. | ✅ activo |
| **Yapo** | ~12.000 | Listado `region-metropolitana.N` (20 por página) y fichas. | ✅ activo |
| **Chilepropiedades** | ~5.700 | Listado `/propiedades/arriendo-mensual/departamento/…/N` y fichas. Respeta su `Crawl-delay: 2`. | ✅ activo |
| TocToc | — | Su robots.txt bloquea `/propiedades/arriendo/` y `/resultados/`. | ⛔ no se lee |
| Economicos.cl / Propiedades Emol | — | Su robots.txt bloquea a los bots de IA. | ⛔ no se lee |
| Goplaceit, iCasas | — | Agregan avisos de los mismos portales. | — |
| Assetplan y otros operadores | — | Publican en Portal Inmobiliario y Yapo. | — |

Facebook Marketplace y los grupos quedan **fuera**: exigen login y sus términos prohíben el scraping.

**Cómo se reparte el trabajo en cada corrida:**
- **Listados completos:** precio, dormitorios, baños, m², comuna, foto y **link original** de todos los avisos.
- **Fichas:** coordenadas, piso, terraza, lavadora, calefacción, etc.
  - Se leen solo para avisos que aún no tienen ficha.
  - Hay un tiempo máximo por portal (70, 45 y 40 min).
  - La primera semana se completa una parte y las siguientes van completando el resto.
- Una corrida completa dura unas 4 horas. GitHub permite hasta 6.

### 1.2 Cómo se extrae cada dato

Cada portal pasa por dos etapas: **páginas de resultados** (lista de avisos) y luego
**página de cada aviso** (ficha completa). En el detalle se combinan tres capas, de
más a menos confiable:

1. **Datos estructurados**: JSON-LD (schema.org), OpenGraph y mapas (`center=lat,lon`).
2. **Ficha técnica**: tablas "Etiqueta / valor" (`Superficie útil`, `Número de piso de la unidad`, `Gastos comunes`…), mapeadas en `SPEC_MAP`.
3. **Texto libre**: reglas en `scraper/extract.py` sobre título + descripción. Detectan negaciones ("sin terraza", "no se aceptan mascotas").

| Dato | Campo | Fuente típica |
|---|---|---|
| Dormitorios / baños | `bedrooms`, `bathrooms` | ficha; si no, "2D2B", "2h-1b", "dos dormitorios" |
| Dirección / comuna | `address`, `comuna` | tarjeta o ficha; la comuna se reconoce de una lista de las 52 de la RM |
| Geolocalización | `lat`, `lon` | mapa del aviso (PI casi siempre); **fase 2**: geocodificar el resto |
| m² útiles / totales | `area_useful_m2`, `area_total_m2` | ficha o "58 m² útiles" |
| Piso | `floor` | "Número de piso de la unidad", "piso 12", "5to piso" (ignora "piso flotante") |
| Terraza | `terrace` | terraza / balcón |
| Conexión lavadora | `washer_connection` | "conexión lavadora", logia, lavadero |
| Calefacción | `heating` | central, losa radiante, radiadores, gas, eléctrica, aire acondicionado, pellet… |
| Refrigerador | `fridge` | refrigerador / refri / frigobar |
| Tipo cocina | `kitchen_type`, `stove_type` | americana / cerrada / integrada / isla · inducción / vitrocerámica / gas |
| Link | `url` | siempre |
| **Metro más cercano** | `metro_station`, `metro_lines`, `metro_dist_m`, `metro_source` | distancia en línea recta desde las coordenadas del aviso a las estaciones de OSM (`docs/data/metro.json`). Si el aviso no tiene coordenadas pero dice "a pasos del metro X", se asocia la estación sin distancia (`metro_source="texto"`) |
| **Extras** | `price_clp`, `common_expenses_clp`, `furnished`, `pets_allowed`, `parking`, `storage`, `orientation`, `elevator`, `pool`, `gym`, `near_metro`, `publisher`, `images` | |

Convención: `null` = el aviso **no informa** el dato; `false` = informa que **no lo tiene**.
En la página, la opción "Incluir avisos que no informan el dato" decide qué hacer con los `null`.

### 1.2b Metro y filtros de ubicación
- `scraper/metro.py` descarga las estaciones del Metro desde OpenStreetMap (Overpass) con sus líneas y colores. Las guarda en `docs/data/metro.json` y las refresca cada 30 días, así que las líneas nuevas aparecen solas.
- En la página:
  - **Comunas:** buscador con casillas y chips, para elegir **varias**.
  - **Metro:** distancia máxima (300 m a 1,5 km, con minutos a pie estimados), una o más **líneas** y/o **estaciones** específicas. Si eliges líneas o estaciones sin distancia, se usa 1 km.
  - **Orden:** "Más cerca del metro".
  - **Mapa:** muestra las estaciones con el radio elegido.
- La distancia se calcula en el navegador contra **todas** las estaciones, así que "a menos de 500 m de la L6" funciona aunque la estación más cercana sea de otra línea.
- La cobertura depende de cuántos avisos traen coordenadas. Portal Inmobiliario casi siempre las trae; para el resto se adelanta la geocodificación (v2).

### 1.3 Normalización y control de calidad
- **Precio**: todo se lleva a CLP. Los avisos en UF se convierten con la UF del día (API pública mindicador.cl). Se guarda el original.
- **Historial**: `first_seen`, `last_seen` y `price_history` (bajas de precio).
- **Avisos caídos**: si una fuente corrió bien y el aviso ya no aparece, queda `active=false` y se borra a los 30 días.
- **Duplicados entre portales**: una huella (`fingerprint`) con comuna + dormitorios + baños + m² + precio. Los avisos con la misma huella quedan marcados con `also_in`, y la página puede ocultarlos.
- **Pruebas**: `tests/test_extract.py` cubre las reglas de texto y el parser genérico. Corren antes de cada scraping.

### 1.4 Scraping responsable
- Respeta `robots.txt`, espera de 2,5 a 4,5 s entre requests y corre 1 vez por semana.
- No evade bloqueos. Si un portal responde 403/429 de forma sostenida, esa fuente se marca como fallida en `meta.json` y el resto sigue.
- Solo se publican datos del inmueble y el **link al aviso original**. Las fotos se enlazan, no se copian, y no se guardan teléfonos ni correos.
- Revisa los términos de uso de cada portal antes de publicar el sitio. Si el sitio es público, conviene una nota de "fuentes" y retirar un portal si lo pide.

### 1.5 Dónde corre cada portal (bloqueos comprobados)

La primera corrida en GitHub Actions (7 dic. 2026) mostró lo siguiente:

| Portal | Desde GitHub Actions | Desde un computador en Chile |
|---|---|---|
| Chilepropiedades | ✅ funciona | ✅ |
| Portal Inmobiliario | ⛔ entrega páginas sin avisos (bloquea servidores) | ✅ 48 avisos por página |
| Yapo | ⛔ responde 403 | ✅ |

Por eso el trabajo quedó repartido así:
- **GitHub Actions** (lunes 05:17): Chilepropiedades, más la publicación de la página.
- **Tu computador** (`actualizar_datos.bat`): Portal Inmobiliario y Yapo.
  - Baja la última versión del repo, lee los portales, sube los datos y GitHub publica solo.
  - `programar_semanal.bat` lo deja programado los lunes a las 09:00, con el registro en `ultima_actualizacion.log`.
  - El computador debe estar encendido y con la sesión iniciada a esa hora.
- **Datos separados:** cada corrida solo actualiza los portales que leyó bien y no toca los avisos de los demás.
- **Sin conflictos de git:** antes de subir, `python -m scraper.combine` junta lo leído con lo que ya está en GitHub (lo usan el workflow y `actualizar_datos.bat`). Esto permite que GitHub y tu computador corran el mismo día.

Resultado de la primera corrida completa (7 dic. 2026): **32.013 avisos** (Portal Inmobiliario 14.160, Yapo 12.150, Chilepropiedades 5.703), todos con su link original.

**Archivos de datos:**
- `data/estado.json`: estado completo para el scraper (fechas, avisos dados de baja, fichas ya leídas). No se publica.
- `docs/data/listings.json`: solo lo que muestra la página. Pesa unos 17 MB, que GitHub Pages entrega comprimidos en unos 2,3 MB.

**Precios mal escritos:** se corrigen al guardar. "$ 19" se toma como UF 19 y "$ 450" como $450.000. Los montos imposibles para un arriendo no se muestran.

---

## 2. Estructura

```
scraper/
  models.py          esquema común (Listing)
  extract.py         reglas de texto: terraza, lavadora, calefacción, piso…
  normalize.py       precios CLP/UF, comunas RM, números chilenos
  combine.py         junta los datos de esta corrida con los de GitHub antes de subir
  htmlparse.py       lectura de HTML 100 % Python (BeautifulSoup), sin DLL: funciona con Smart App Control de Windows
  metro.py           estaciones del Metro (OSM) y distancia a la más cercana
  http.py            cliente educado (robots, delays, reintentos)
  sources/
    base.py          Source + parser genérico (JSON-LD, ficha, texto)
    portalinmobiliario.py
    yapo.py
    chilepropiedades.py
  run.py             orquesta, fusiona con la corrida anterior, escribe docs/data
docs/                ← lo que se publica en GitHub Pages
  index.html, app.js, style.css, favicon.svg
  data/listings.json, data/meta.json, data/metro.json
tests/               reglas de texto, metro y parsers de cada portal (HTML real recortado)
.github/workflows/scrape.yml   scraping semanal
.github/workflows/deploy.yml   publicación en GitHub Pages
ver_pagina.bat                 ver la página en tu computador
actualizar_datos.bat           lee Portal Inmobiliario y Yapo desde tu computador y publica
programar_semanal.bat          programa lo anterior los lunes a las 09:00
```

## 3. Puesta en marcha

### 3.1 Ver la página en tu computador (Windows)
Doble clic en **`ver_pagina.bat`** y abre <http://localhost:8000>.
También puedes usar `python -m http.server 8000 -d docs`.

### 3.2 Subir a GitHub (una sola vez)
Doble clic en **`publicar_primera_vez.bat`**. Mueve los workflows a `.github/workflows/` y sube todo al repo (Git te pedirá iniciar sesión la primera vez).
También puedes hacerlo a mano en la carpeta del proyecto (`C:\Users\benja\OneDrive\Documents\arriendo-santiago`), después de mover los dos `.yml` de `_mover_a_.github_workflows` a `.github\workflows`:

```bat
git init -b main
git add .
git commit -m "Primera versión: buscador de arriendos"
git remote add origin https://github.com/benjajul/arriendo-santiago.git
git push -u origin main
```

### 3.3 Activar GitHub Pages y el scraping
1. En el repo, ve a **Settings → Pages → Build and deployment → Source** y elige **GitHub Actions**.
2. Ve a **Settings → Actions → General → Workflow permissions** y marca **Read and write permissions**.
3. En **Actions → Publicar página → Run workflow** haces la primera publicación. Después se publica solo cada vez que cambia algo en `docs/`.
4. Para la primera corrida del scraping, ve a **Actions → Scraping semanal de arriendos → Run workflow**:
   - Con **snapshot** marcado solo baja el HTML real de cada portal, para calibrar los selectores.
   - Sin marcar hace la corrida completa, guarda los datos y vuelve a publicar la página.

| Workflow | Cuándo corre | Qué hace |
|---|---|---|
| `deploy.yml` | al cambiar `docs/`, a mano, o al terminar el scraping | publica `docs/` en GitHub Pages |
| `scrape.yml` | lunes 05:17 (hora de Chile) o a mano | pruebas → scraping → guarda `docs/data/` → publica |

### 3.4 Correr el scraper localmente
```bash
python -m venv .venv && .venv\Scripts\activate
pip install -r requirements.txt
python -m pytest -q
set SAVE_HTML_DIR=snapshots && python -m scraper.run --sources yapo --max-pages 2 --max-details 10
```

> Antes de la primera corrida, `docs/data/listings.json` está vacío y la página muestra "Los avisos se están reuniendo".

## 3b. La página

Está hecha con HTML, CSS y JavaScript sin frameworks ni compilación: `docs/index.html`, `docs/style.css` y `docs/app.js`. Lee los JSON de `docs/data/` y filtra todo en el navegador.

- **Filtros:** precio (con o sin gastos comunes), varias comunas, dormitorios, baños, m², piso, metro (distancia, líneas, estaciones), equipamiento y cocina. En "Más opciones" están el portal, los avisos nuevos y los duplicados.
- **Filtros activos:** aparecen como chips arriba de los resultados y se quitan con un clic.
- **Links compartibles:** la URL guarda todos los filtros y la vista.
- **Fichas:** precio, gastos comunes, metro más cercano con su línea y los minutos a pie, datos principales y equipamiento. El botón **Ver aviso original** lleva al portal. Si el mismo depto está en otro portal, también se enlaza.
- **Gastos comunes:** cada ficha muestra el arriendo, los gastos comunes y el total mensual. Se puede filtrar por un máximo de gastos comunes y sumarlos al precio.
- **Más filtros:**
  - Lo que tiene el edificio: ascensor, conserjería, piscina, gimnasio, quincho y lavandería.
  - Trato directo con el dueño.
  - Orientación (norte, oriente, poniente, sur).
- **Mapa:**
  - **Colorear por** precio, precio por m², gastos comunes, dormitorios o portal. La leyenda se calcula con los resultados filtrados y cada clase se oculta o muestra con un clic.
  - **Mi punto:** un punto de referencia arrastrable (trabajo, universidad) con un radio de 500 m a 5 km. Filtra la lista, muestra la distancia en cada ficha y permite ordenar por cercanía.
  - **Zona visible:** opción para filtrar también la lista por lo que se ve en el mapa.
  - **Fichas en el mapa:** al pasar el mouse se ve el precio, y al hacer clic una ventana con foto, gastos comunes, total, datos y link al aviso.
  - Las estaciones de metro se pueden mostrar u ocultar.
- **Móvil:** los filtros se abren como una hoja desde abajo con el botón "Ver N resultados". En pantallas anchas quedan fijos al costado.

## 4. Hoja de ruta

- [x] **v0** Esqueleto: esquema, extracción por texto (47 pruebas), parser genérico, PI + Yapo en borrador, workflow semanal y página con filtros y mapa.
- [x] **v0.3** Página final: diseño responsivo, filtros como hoja en móvil, chips de filtros activos, links compartibles, publicación automática con GitHub Actions.
- [x] **v1** Scrapers ajustados al HTML real de Portal Inmobiliario, Yapo y Chilepropiedades, con pruebas.
- [ ] **v2** Geocodificar avisos sin coordenadas, reutilizando `geocodificador-chile` (limpieza de direcciones, Nominatim/Photon con caché SQLite y validación por comuna). La caché se guarda en el repo para no repetir consultas.
- [x] **v0.2** Distancia a estaciones de Metro (OSM), filtros por distancia, línea y estación, y selección de varias comunas.
- [ ] **v3** Alertas: comparar con la semana anterior y avisar de nuevos avisos que calcen con una búsqueda guardada (issue de GitHub o correo).
