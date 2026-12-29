# Radar Queltehue

Arriendos, venta de viviendas y autos de varios portales en un solo buscador (antes "Arriendo Santiago"). El logo está en `docs/logo-1024.png`.

Página: **https://benjajul.github.io/arriendo-santiago/**, una pantalla inicial para
elegir sección: **Arriendos Santiago** (`/arriendos/`), **Autos** (`/autos/`) y, en
preparación, Venta de viviendas, Terrenos, Arriendos V Región, Vacaciones y Bicicletas (ver
[sección 7](#7-plataforma-secciones-y-próximas-etapas)). Todas comparten diseño y el
menú de la cabecera lleva de una a otra.
Los autos se explican en la [sección 5](#5-autos) y el histórico de avisos en la [sección 6](#6-histórico-de-avisos).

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
  robots.py          robots.txt con comodines (* y $), como lo leen Google y la RFC 9309
  autos/             scraper de autos (ver sección 5)
docs/                ← lo que se publica en GitHub Pages
  index.html, inicio.css   pantalla inicial (elegir sección)
  comun.js, style.css, favicon.svg   compartidos: lista de secciones, carga, guardados, estilos
  arriendos/index.html, arriendos/app.js
  data/listings.json, data/meta.json, data/metro.json   (datos de arriendos)
  autos/index.html, autos/app.js, autos/autos.css, autos/data/autos.json
tests/               reglas de texto, metro y parsers de cada portal (HTML real recortado)
.github/workflows/scrape.yml   scraping semanal
.github/workflows/deploy.yml   publicación en GitHub Pages
ver_pagina.bat                 ver la página en tu computador
actualizar_datos.bat           lee desde tu computador los portales que bloquean a GitHub (arriendos y autos) y publica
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

## 3b. La página (rediseño "buscador urbano minimalista", dic. 2026)

Está hecha con HTML, CSS y JavaScript sin frameworks ni compilación: `docs/arriendos/index.html`, `docs/style.css` y `docs/arriendos/app.js`. Lee los JSON de `docs/data/` y filtra todo en el navegador.

**Diseño**
- **Paleta:** grafito `#252B31`, naranja quemado `#E45B3B` para foco y selección, gris niebla `#F4F5F6`, blanco y gris medio.
  - Los botones y textos naranjos usan `#C9482A`, y el texto secundario `#646D76`, para cumplir el contraste AA.
- **Tipografía:** Inter si está instalada; si no, la del sistema. No se descarga ninguna fuente.
- **Estructura:**
  - Cabecera compacta con buscador y botón "Buscar".
  - Filtros en cinco grupos: Presupuesto mensual, Ubicación y metro, El departamento (con "Más características" plegable), El edificio (plegable) y Más opciones (plegable).
  - Cuando un grupo plegado tiene filtros activos, muestra una insignia con la cantidad.
  - Resumen con el conteo, los chips de filtros activos, "Limpiar" y el orden.

**Vistas**
- **Lista:** la vista base.
- **Lista y mapa:** vista dividida, por defecto en pantallas de 1200 px o más.
  - El ancho se ajusta arrastrando el separador o con las flechas del teclado, y se recuerda.
  - Al pasar el mouse por una tarjeta se resalta su punto en el mapa. Al hacer clic en un punto se marca su tarjeta.
- **Mapa:** solo el mapa.
- **En móvil:** se alterna entre Lista y Mapa, y los filtros se abren como hoja inferior con el botón fijo "Ver N resultados".

**Tarjetas**
- Precio dominante y una línea "+ gastos comunes = total al mes".
- Comuna o dirección, metro con distancia aproximada en línea recta y minutos estimados, y dormitorios, baños, m² y piso.
- Hasta 5 etiquetas de equipamiento más "+N".
- Lo que el aviso dice explícitamente que no tiene (`false`) aparece tachado. Lo que no informa (`null`) dice "No informado".
- Botón "Ver aviso original" y los posibles duplicados en otros portales.

**Comparar:** marca hasta 3 avisos y compara arriendo, gastos comunes, total, comuna, dormitorios, baños, m², precio por m², piso, metro y equipamiento. El mejor valor de cada fila se marca en verde.

**Estados**
- **Carga y error:** esqueleto mientras carga; si falla, mensaje de error con "Reintentar".
- **Cero resultados:** ofrece quitar un filtro a la vez, sin quitarlos solos.
- **Resultados parciales:** un aviso indica cuántos resultados no informan algún dato filtrado y permite verlos excluidos con un clic.
- **Mapa:** muestra cuántos avisos tienen ubicación.

**Se conserva todo lo anterior:**
- Todos los filtros y su semántica (incluida la diferencia `null`/`false`).
- La URL compartible, ahora también con la vista (`vista=lista|dividida|mapa`).
- Mi punto con radio y orden por cercanía, la zona visible, la leyenda interactiva y las capas de metro.

**Validación** (navegador automático a 360, 768, 1024 y 1440 px, sin errores de JavaScript ni desborde horizontal):
- Cada filtro cambia los resultados y vuelve al estado inicial.
- Cada chip quita solo su filtro, y "Limpiar" restaura el estado inicial.
- El conteo coincide entre la lista y el mapa (con ubicación + sin ubicación).
- La URL restaura la búsqueda y mi punto filtra y ordena.
- La leyenda y las capas responden, y los enlaces originales abren en otra pestaña.
- La hoja de filtros en móvil aplica los filtros.
- Se puede navegar con el teclado y el foco es visible.
- Con terraza: se incluyen los `null` solo si está activa la opción de incluir avisos que no informan el dato, y los `false` nunca.

## 3c. Mejoras estéticas y funcionales (informe de propuesta, dic. 2026)

Se aplicó el "Informe de Propuesta de Mejora Estética y Funcional". Lo personal (guardados, búsquedas, última visita) queda **solo en el navegador de cada persona** (`localStorage`): no hay cuentas ni servidor, y nada sale del equipo.

| Punto del informe | Cómo quedó |
|---|---|
| Error al cargar datos | `docs/comun.js` reintenta 4 veces (0, 1, 3 y 6 s) y muestra "Reintentando la carga (n de 4)…". Si igual falla, usa la última copia guardada en el navegador (Cache Storage) con un aviso, o muestra un mensaje claro que reintenta solo cada 30 s. |
| Monitoreo | `.github/workflows/monitor.yml` revisa la página publicada después de cada despliegue y todos los días: que ambos JSON carguen, tengan un mínimo de avisos y no lleven más de 10 días sin actualizarse. Si falla, GitHub te avisa por correo. |
| Identidad y paleta | Azul noche `#172A46` + blanco + el acento existente; Inter se mantiene. Tarjetas con elevación suave al pasar el mouse (se desactiva con "reducir movimiento"). |
| Favoritos persistentes | Corazón en cada tarjeta; chip y pestaña "Guardados"; aviso si alguno ya no está publicado; "Parecidos a tus guardados" (arriendos: misma comuna y dormitorios, ±15 %; autos: mismo modelo, ±1 año, ±15 %). |
| Historial y búsquedas guardadas | Botón "Búsquedas": guarda la búsqueda actual con nombre (hasta 20) y lista las 8 recientes. Cada una es un link de la propia página. |
| Alertas de nuevos avisos | Al volver: "N avisos nuevos desde tu última visita · Ver solo esos". Si abres una búsqueda guardada, cuenta desde la última vez que abriste esa búsqueda. Chip "Nuevos para ti". (No hay correo: sería necesario un servidor.) |
| Orden inteligente | Arriendos: "Más bajo para su comuna" (precio contra la mediana de la misma comuna y dormitorios, con ≥20 avisos; se omiten diferencias de más de 60 %, que casi siempre son errores del aviso). Autos ya tenía "bajo la mediana de referencia". |
| Filtros rápidos | Fila de chips sobre los resultados (presupuesto, dormitorios, metro a 10 min, terraza, mascotas…; en autos: automática, km, año, carrocería, único dueño). |
| Configuración guardada | La URL y las búsquedas guardadas conservan filtros, orden y vista. |
| Mapa | Agrupación de puntos (Leaflet.markercluster) con el color de la mayoría del grupo; se desagrupa al acercarse (zoom 16) y se puede apagar en "Capas y leyenda". El cruce lista ↔ mapa resalta también el grupo que contiene el aviso. |
| Móvil | Barra inferior fija (Lista, Mapa, Filtros, Guardados, Búsquedas; en autos: Antes de comprar) con contadores. |
| Métricas | Opcionales y apagadas: si quieres medir uso sin cookies, crea una cuenta gratuita en GoatCounter y pon tu código en `const GOATCOUNTER = ""` dentro de `docs/comun.js`. Cuenta vistas, clics a avisos originales, guardados y búsquedas. |

No se implementó (requiere servidor o datos que no hay): tiempo de viaje real puerta a puerta, mapa de calor de precios con datos suficientes (la mayoría de los avisos no trae coordenadas) y alertas por correo.

## 4. Hoja de ruta

- [x] **v0** Esqueleto: esquema, extracción por texto (47 pruebas), parser genérico, PI + Yapo en borrador, workflow semanal y página con filtros y mapa.
- [x] **v0.3** Página final: diseño responsivo, filtros como hoja en móvil, chips de filtros activos, links compartibles, publicación automática con GitHub Actions.
- [x] **v1.1** Rediseño UX/UI según la propuesta "buscador urbano minimalista".
- [x] **v1** Scrapers ajustados al HTML real de Portal Inmobiliario, Yapo y Chilepropiedades, con pruebas.
- [ ] **v2** Geocodificar avisos sin coordenadas, reutilizando `geocodificador-chile` (limpieza de direcciones, Nominatim/Photon con caché SQLite y validación por comuna). La caché se guarda en el repo para no repetir consultas.
- [x] **v0.2** Distancia a estaciones de Metro (OSM), filtros por distancia, línea y estación, y selección de varias comunas.
- [x] **v1.2** Mejoras del informe: guardados, búsquedas, novedades desde la última visita, chips rápidos, grupos en el mapa, barra inferior móvil, carga robusta y monitoreo.
- [ ] **v3** Alertas por correo de búsquedas guardadas (requiere un servidor o issues de GitHub).

---

## 5. Autos

Misma idea y misma línea de diseño que arriendos: varios portales en una sola
búsqueda, siempre con el link al aviso original, y los datos que importan al
comprar ordenados para compararlos.

### 5.1 Portales

| Portal | Qué tiene | Cómo se lee | Dónde corre |
|---|---|---|---|
| **Chileautos** | el más grande (~90.000 avisos), nuevos, usados y automotoras | su robots.txt bloquea los parámetros de búsqueda y paginación; se usan las ~5.500 páginas de listado de su sitemap `stock-listings.xml` (marca, tipo, región, vendedor), cada una con ~23 autos en JSON-LD `OfferCatalog`, de la más específica a la más general (máx. 1.500 por corrida). Las fotos `cars/dealer/` o `cars/private/` dicen si vende una automotora o un particular | GitHub (si bloquea, tu computador) |
| **Yapo** | usados de particulares y automotoras (~35.000) | listados `/autos-usados.N` (20 por página; tarjetas `.card_title`, `.card_price`, `.card_spec`, `.card_companyName`) + ficha con JSON-LD `Car` | tu computador (bloquea a GitHub) |
| **Mercado Libre Autos** | nuevos (0 km), usados y automotoras | listados por marca con paginación `_Desde_` (permitida) y fichas `_JM` | tu computador |
| ~~Kavak~~ | | su robots.txt bloquea a todo robot que se presente como `mozilla/5`, que es como empieza nuestro User-Agent: ante la duda, **no se lee** | |
| **Automotoras en Mercado Libre** | stock completo de las tiendas oficiales (Kovacs, Salfa, Pompeyo, Ditec, HM, Difor…) | búsqueda por marca `/<marca>/_Tienda_all`, que no queda cortada en ~2.000 avisos; el nombre de la automotora queda en `seller` | tu computador |
| **Yapo autos nuevos** | sección `/autos-nuevos` | igual que usados | tu computador |
| **Autocorp Seminuevos** (sitio propio) | seminuevos | sitemap + fichas `/vehicles/<id>`, siguiendo los links entre fichas | GitHub |
| **Derco** (catálogo 0 km) | ~66 modelos de Suzuki, Mazda, Renault, Changan, Haval… con precio de lista "desde – hasta" | sitemap `sitemap-vehicles.xml`; se marcan `catalog: true` y no entran al precio de referencia | GitHub |
| ~~Autosusados.cl~~ | | robots.txt abierto, pero hoy muestra 0 avisos | |
| ~~pompeyousados.cl, salfa.cl, yusic.cl~~ | | el sitio propio arma el stock con JavaScript o no lo publica; su stock llega por Mercado Libre, Chileautos y Yapo | |
| ~~Autocosmos~~, ~~Economicos~~ | | su `robots.txt` bloquea expresamente a asistentes de IA y pide 20 s: **no se leen** | |
| ~~Facebook Marketplace~~ | | sus términos prohíben la lectura automática | |

`robots.txt` ahora se lee con comodines (`*`, `$`) y la regla más específica gana,
igual que Google. Si un portal responde "prohibido" 3 veces seguidas, se deja para
la próxima corrida sin insistir.

**Agregar una automotora:** sumar una entrada en `AUTOS_DEALERS`
(`scraper/autos/automotoras.py`) con su dominio, páginas o sitemap y el patrón de URL
de sus fichas. Usa el mismo parser genérico y respeta su robots.txt.

### 5.2 Cómo se extraen los datos

Los portales de autos cambian sus clases CSS seguido, así que cada página se lee en
tres capas y no se depende de una sola (`scraper/autos/base.py`):

1. **JSON-LD de schema.org** (`Car`, `Vehicle`, `Product`, `Offer`): marca, modelo,
   año, km, combustible, transmisión, motor, precio, vendedor (`AutoDealer` = automotora).
2. **JSON de la aplicación** (`__NEXT_DATA__`, `application/json`): objetos que
   parecen un auto (precio + año/km/marca) y traen link a un aviso del portal.
3. **Tarjetas**: cada link a un aviso; se sube hasta el bloque que muestra el precio
   y se lee su texto (precio, año, km, combustible, ubicación…).

En la ficha se suman la tabla de características y la descripción, donde aparece lo
que más pesa al comprar (`scraper/autos/extract.py`):

| Grupo | Datos |
|---|---|
| Vehículo | marca, modelo, versión, año, km, estado (nuevo / seminuevo / usado), carrocería, combustible, transmisión, tracción, cilindrada, potencia, puertas, asientos, color |
| Historia | único dueño o n.º de dueños, mantenciones al día, papeles al día (permiso, revisión técnica), si tuvo choques |
| Venta | particular o automotora, garantía, financiamiento, recibe auto en parte de pago, precio conversable, región y comuna |
| Equipamiento | aire acondicionado, cámara de retroceso, sensores, CarPlay / Android Auto, cuero, techo solar, llantas, airbags, ABS |

Igual que en arriendos, `null` = el aviso no lo dice y `false` = dice que no tiene
("sin choques" guarda `crashed: false`).

Calculados (`scraper/autos/run.py` y la página):
- **Precio de referencia**: mediana de los avisos de la misma marca, modelo y año
  (o ±1 año si hay menos de 4). La tarjeta dice si el auto está bajo, en línea o
  sobre esa mediana. No es una tasación.
- **Km por año**, con aviso de uso alto sobre 25.000 km/año.
- **Costo de compra** de un usado: precio + impuesto a la transferencia (1,5 % del
  mayor valor entre precio y tasación fiscal del SII; sin la tasación se calcula
  sobre el precio, por eso dice "desde") + inscripción en el Registro Civil (≈ $36.030).
- **Mismo auto en dos portales**: marca, modelo, año, km (al millar) y precio
  (±$100.000) iguales. Se muestra una vez, con links a los dos.

### 5.2b Carrocería trazable e identidad del modelo (dic. 2026)

Corrige lo que detectó el informe de auditoría (v2.1): sedanes y hatchbacks aparecían
como camionetas porque la carrocería se deducía de palabras sueltas de la descripción
("familiar", "4 puertas", "doble cabina" en el texto de la automotora).

- **Identidad** (`scraper/autos/normalizer.py`): marca + **modelo completo** según
  `catalogo_modelos.csv` (≈420 modelos curados con sus alias: "Grand Vitara", "Santa Fe",
  "Tiggo 7", "Ram 700"…). La versión queda aparte. Ya no hay modelos como "Kia Motors".
- **Carrocería** (`scraper/autos/carrocerias.py`) separa tres evidencias: el *campo* de
  carrocería del portal (`body_original`, sin tocar), el *catálogo* del modelo (curado o,
  si falta, el consenso de los campos de otros avisos) y palabras inequívocas del *título*.
  "Camioneta" nunca se convierte en pickup. Estados: `verificado` (portal = catálogo),
  `probable`, `pendiente`, `conflicto` y `sin_datos`; solo los dos primeros se publican.
  Cada aviso guarda su evidencia, la versión del clasificador y del catálogo.
- **Auditoría** (`scraper/autos/auditoria.py`): `data/auditoria_carrocerias.csv` lista
  conflictos y pendientes para revisar; `python -m scraper.autos.auditoria evaluar` mide
  precisión, recall, matriz de confusión, cobertura automática y tasa de revisión contra
  `tests/carrocerias_etiquetadas.csv`. Ese conjunto son casos construidos: para una
  medición real hay que sumar una muestra de avisos revisada por una persona.
- **Rehacer sin leer portales:** `python -m scraper.autos.run rehacer` y
  `python -m scraper.run --rehacer` recalculan todo desde el estado guardado.

Resultado con los datos del 14-dic-2026: la carrocería publicada pasó de 6.240 avisos
(con errores como Corolla o Swift en pickup) a ≈14.350 trazables; 20 quedan en conflicto
para revisión y ≈3.800 pendientes (modelos que existen en dos carrocerías, como Yaris).

**Otros cambios del informe:** precio de referencia con N, rango intercuartil, años,
transmisión y confianza ("suficiente" desde 10 avisos con precios poco dispersos; si no,
"Referencia limitada" sin color); km/año como aproximación comparada con el percentil de
su carrocería; historia como "el aviso declara"; filtros de carrocería, historia y
equipamiento solo con lo informado ("No identificada" como opción explícita); control
visible de datos no informados; búsqueda libre sobre atributos confirmados con sinónimos;
costo de transferencia parametrizado (1,5 % del mayor valor entre precio y tasación,
inscripción $39.240 según ChileAtiende, consultado 14-12-2026); catálogo 0 km separado;
avisos de desarme fuera de la página; rebajas de precio visibles (arriendos y autos);
m² totales y "total parcial" en arriendos.

### 5.3 La página

`docs/autos/` usa la hoja de estilos de arriendos (`../style.css`) más
`autos.css`. Filtros agrupados como en el PDF: **Presupuesto** (con "comparar por
costo de compra" y "solo bajo el precio de referencia"), **El auto** (marcas con
conteo, modelo, años, km, estado, transmisión, combustible, carrocería, 4x4),
**Historia y venta**, **Equipamiento** y **Más opciones** (región, portal, nuevos de
esta semana, incluir no informados, duplicados). Chips de filtros activos, link
compartible con los filtros, comparación de hasta 3 autos (22 filas) y la guía
**Antes de comprar**: certificado de anotaciones vigentes, multas, revisión técnica,
permiso y SOAP, tasación fiscal, historial, revisión mecánica, transferencia (con
links a ChileAtiende) y una calculadora del costo de transferencia.

### 5.4 Correr y revisar

```bash
python -m scraper.autos.run --sources yapo --max-pages 2 --max-details 5      # prueba rápida
SAVE_HTML_DIR=snapshots python -m scraper.autos.run --sources chileautos --max-pages 2 --max-details 3
```

Al terminar, cada portal informa qué porcentaje de avisos trae cada dato
(`Datos completos (%)` en la consola y `fill` en `docs/autos/data/meta.json`).
Si un portal baja de golpe a 0 % en algo, cambió su página: guarda el HTML con
`SAVE_HTML_DIR` y ajusta su clase en `scraper/autos/sources.py`.

Las pruebas usan la estructura real de Yapo, Chileautos, Autocorp y Derco revisada en
el navegador el 13 dic. 2026 (tarjetas, JSON-LD y robots.txt). Mercado Libre no se
revisó en vivo porque su robots.txt bloquea a los asistentes de IA (`Claude-User`);
el scraper sigue las reglas del grupo `*`.

---

## 6. Histórico de avisos

La carpeta **`historico/`** guarda lo que se vio en cada corrida para analizar precios
y mercado en el tiempo (detalle y ejemplos en [`historico/README.md`](historico/README.md)):

- `avisos.csv.gz`: una fila por aviso visto alguna vez, con sus características.
- `observaciones/AAAA/AAAA-MM-DD.csv.gz`: el precio de cada aviso visto ese día.
- `corridas.csv`: qué se leyó de cada portal en cada corrida.

Desde el 25-dic-2026 hay dos capas: los CSV (fuente de verdad, solo se agrega) y una base
SQLite tipada con un modelo común a todas las secciones (avisos con alta, baja y días
publicado; observaciones de precio por fecha; cambios de características; serie semanal
con mediana y cuartiles). Las bajas solo se cuentan en corridas completas del portal.
`historico/series/semanal.csv` se abre directo en Excel.

El primer registro es el de arriendos del 7 dic. 2026 (32.257 avisos). Cada vez que el
scraper publica (GitHub o `actualizar_datos.bat`) registra el día, juntándolo con lo
que ya está en GitHub, y lo sube. `python -m scraper.historico sqlite` arma una base
SQLite con vistas listas (precio semanal por comuna y dormitorios, cambios de precio,
autos por marca y modelo). Código: `scraper/historico.py`, solo biblioteca estándar.

---

## 7. Plataforma: secciones y próximas etapas

**Pantalla inicial** (`docs/index.html`): una tarjeta por sección con su conteo y fecha
de actualización (lee solo los `meta.json`, que pesan poco), "Volver a…" la última
sección visitada y las secciones en preparación como "Próximamente". Los links antiguos
de arriendos (con filtros en la raíz) redirigen solos a `/arriendos/`.

**Agregar una sección**: una entrada en `SECCIONES` (`docs/comun.js`) con su título,
descripción, ícono y carpeta. Con `estado: "pronto"` aparece como Próximamente; al
pasar a `"activa"` aparece en el inicio con su conteo y en el menú de todas las páginas.

| Etapa | Sección | Alcance | Portales candidatos (se revisa robots.txt y términos de cada uno antes de leerlo) |
|---|---|---|---|
| 1 ✅ | Inicio + estructura + base histórica v2 | | |
| 2 ✅ | Venta de viviendas | casas y departamentos, RM y V Región; precio en UF y pesos, UF/m² | Portal Inmobiliario (`/venta/`), Yapo, Chilepropiedades |
| 3 ✅ | Arriendos V Región | piezas, departamentos y casas: Valparaíso, Viña, Concón, Quilpué, Villa Alemana | mismos portales, región de Valparaíso |
| 4 ✅ | Terrenos | sitios, parcelas y lotes, RM y V Región; precio por m² y por hectárea | Portal Inmobiliario (`/venta/terreno/`), Yapo, Chilepropiedades |
| 5 ✅ | Vacaciones | cabañas, casas y departamentos por temporada, litoral central (Concón a Pichilemu) | avisos de "arriendo de temporada" de los mismos portales |
| 6 ✅ | Bicicletas | nuevas y usadas (ruta, montaña, urbanas, eléctricas), RM y V Región; marca, aro, talla, material, cambios | Yapo (bicicletas), Mercado Libre, tiendas con catálogo propio que lo permitan |

Airbnb y Booking quedan fuera: sus términos prohíben leer los avisos con programas.
Cada sección nueva reutiliza el motor de arriendos (`scraper/sources/`), la misma
página con sus filtros propios y el histórico común.

---

## 8. Venta de viviendas (`/venta/`, desde el 26-dic-2026)

Casas y departamentos en venta en la Región Metropolitana y la V Región, con precio en UF
(y su equivalente en pesos), UF por m² útil, tipo, región, comuna, metro (solo RM) y el resto
de los filtros de arriendos.

- **Portales** (`scraper/sources/venta.py`), mismas tarjetas que en arriendo, revisadas el 26-dic-2026:
  - Yapo: `/bienes-raices-venta-de-propiedades-apartamentos|casas/<region-metropolitana|valparaiso>`
    (≈43.000 avisos). Se lee desde tu computador.
  - Portal Inmobiliario: `/venta/<departamento|casa>/<comuna>-<metropolitana|valparaiso>`. Desde tu computador;
    su robots.txt se revisa en cada corrida.
  - Chilepropiedades: `/propiedades/venta/<departamento|casa>/<region-metropolitana-de-santiago-rm|region-de-valparaiso-v>`
    (≈31.800 avisos, Crawl-delay 2). Desde GitHub, los lunes.
- **Tiempo máximo y rotación.** Son más de 70.000 avisos, así que cada portal tiene un tiempo máximo
  para los listados (`--listing-minutes`) y cada semana empieza por una búsqueda distinta. Un aviso que
  no aparece en una lectura incompleta no se da de baja: se retira a los 30 días sin verse. El histórico
  marca esas corridas (`lectura_completa = 0`) y no cuenta bajas con ellas.
- **Precios.** "$ 4.500" se toma como UF 4.500; fuera de UF 300 a 200.000 (o $5 millones a $30.000 millones)
  el aviso queda sin precio.
- **Comunas de la V Región.** Solo se reconocen en las secciones que las piden (en arriendos de Santiago,
  "Av. Viña del Mar, Las Condes" sigue siendo Las Condes).
- **Página.** `docs/venta/index.html` usa el mismo `arriendos/app.js` con `window.SECCION = { venta: true, … }`:
  presupuesto en UF, filtros de tipo y región, "más bajo para su comuna" por comuna, tipo y dormitorios.
- **Correr:** `python -m scraper.run --seccion venta` (o `--sources yapo --max-pages 2` para probar).

## 9. Arriendos V Región (`/arriendos-v/`, desde el 29-dic-2026)

Piezas, departamentos y casas en arriendo en la región de Valparaíso, con el mismo buscador de arriendos
(`docs/arriendos-v/index.html` usa `arriendos/app.js` con `window.SECCION = { id: "arriendos_v", tipos: true, sinMetro: true, centro: […] }`):
filtro y chips de tipo, sin filtros de metro, mapa centrado en Valparaíso y Viña.

- **Portales** (`scraper/sources/arriendos_v.py`), revisados el 29-dic-2026:
  - Yapo: `/bienes-raices-alquiler-<apartamentos|casas|cuartos>/valparaiso` (unos 1.660 deptos, 670 casas y 290 piezas). Una pieza cuenta como 1 dormitorio.
  - Chilepropiedades: `/propiedades/arriendo-mensual/<departamento|casa>/v-region-de-valparaiso/<n>` (no tiene categoría de piezas). Corre en GitHub.
  - Portal Inmobiliario: `/arriendo/<departamento|casa>/<comuna>-valparaiso`, desde tu computador.
- **Portal Inmobiliario se turna.** Bloqueó el 27-dic (5.060 avisos leídos de unos 14.000), así que ahora va más lento
  (`pacing = (6, 11)` segundos entre páginas, espera de 2 minutos y ritmo 1,5 veces más lento tras cada 403) y lee una sección por semana:
  semanas ISO impares la venta, semanas pares los arriendos V Región. La semana que no le toca, la corrida queda como incompleta
  para ese portal y el histórico no da sus avisos por retirados.
- **Datos:** `docs/arriendos-v/data/`, estado `data/arriendos_v_estado.json`, histórico con el nombre `arriendos_v`.
- **Correr:** `python -m scraper.run --seccion arriendos_v` (o `--sources yapo --max-pages 2` para probar).

## 9b. Terrenos (`/terrenos/`, desde el 29-dic-2026)

Sitios, parcelas y terrenos en venta en la RM y la V Región (`scraper/sources/terrenos.py`, página `docs/terrenos/index.html`
con `window.SECCION = { terrenos: true, … }`). La superficie que manda es la del terreno (`area_total_m2`): de ahí salen el
filtro "Superficie desde", el orden por UF/m², la UF por hectárea (desde 1 ha) y la mediana por comuna y tipo, que en terrenos
compara precio por m².

- **Yapo** (desde tu computador): `/bienes-raices-venta-de-propiedades-lotes-y-terrenos/<region>` (unos 4.000 en la RM y 2.540 en la V)
  y `...-fincas/<region>` (parcelas con casa). Si la tarjeta trae dos superficies, la primera es lo construido.
- **Chilepropiedades** (GitHub): `/propiedades/venta/<terreno|parcela|sitio>/<region>/<n>`; "4 ha" se pasa a m².
- **Tipo:** parcela, sitio o terreno (incluye agrícolas e industriales), según la categoría del portal y el título.
- **Precios válidos:** UF 100 a UF 2.000.000 (o $2 millones a $80.000 millones); lo de afuera es un error del aviso.
- Portal Inmobiliario queda para más adelante, para no sumarle carga mientras se turna entre venta y arriendos V Región.
- **Correr:** `python -m scraper.run --seccion terrenos` (o `--sources yapo --max-pages 2` para probar).

## 9c. Vacaciones (`/vacaciones/`, desde el 29-dic-2026)

Casas, departamentos y cabañas por noche o por temporada en el litoral central, de Papudo a Pichilemu y Bucalemu
(`scraper/sources/vacaciones.py`; página `docs/vacaciones/index.html` con `window.SECCION = { vacaciones: true, … }`).

- **Yapo** (desde tu computador): `/bienes-raices-alquiler-vacaciones/<valparaiso|ohiggins>` y `...-casas-de-playa/<region>`.
- **Chilepropiedades** (GitHub): `/propiedades/arriendo-diario/<departamento|casa>/v-region-de-valparaiso/<n>`; en la VI Región no publica arriendo diario.
- Solo comunas de la costa (`LITORAL`): Lago Rapel, Olmué y el interior quedan fuera. Se sumaron las comunas costeras de la
  VI Región (Navidad, Litueche, La Estrella, Pichilemu, Paredones) y alias como Maitencillo, Tunquén, Matanzas o Punta de Lobos.
- Del texto del aviso se leen la **capacidad** ("10 personas"), a qué corresponde el **precio** (noche, semana o mes) y la **vista al mar**.
  La mediana de "más bajo para su comuna" compara solo avisos con el mismo tipo de precio.
- Airbnb y Booking quedan fuera: sus términos prohíben leer los avisos con programas.
- **Correr:** `python -m scraper.run --seccion vacaciones`.

## 9d. Bicicletas (`/bicicletas/`, desde el 29-dic-2026)

Bicicletas nuevas y usadas en la RM y la V Región, con su propio lector (`scraper/bicicletas/`) y su propia página
(`docs/bicicletas/`, con el estilo de autos).

- **Yapo** (desde tu computador): `/anuncios-clasificados-deportes-y-ocio-bicicletas/<region-metropolitana|valparaiso>` (unas 16.000).
  Solo se leen los listados, sin fichas; cada semana empieza por otra región y tiene 70 minutos.
- `leer.py` reconoce **tipo** (montaña, ruta, gravel, urbana, eléctrica, plegable, BMX, infantil), **marca**, **aro**, **talla**,
  **material**, **suspensión** y año del modelo en el título y la descripción, y deja fuera **repuestos y accesorios**
  (pedales, cascos, ruedas, rodillos, marcos sueltos…).
- **Mediana de parecidas:** mismo tipo, estado y material (o solo tipo y estado), con 8 avisos o más.
- Mercado Libre queda fuera: su robots.txt no lo permite.
- **Correr:** `python -m scraper.bicicletas.run` (o `--max-pages 2` para probar).

## 10. Tarea semanal en Windows

`programar_semanal.bat` (usa `programar_semanal.ps1`) crea la tarea "Arriendo Santiago": lunes 09:00, y si a esa hora el computador
estaba apagado, dormido o sin sesión, corre apenas vuelvas a entrar. Despierta al computador de la suspensión y no se corta con batería.
Deja en `tarea_diagnostico.txt` cómo estaba la tarea antes y después, la última corrida y su resultado.
