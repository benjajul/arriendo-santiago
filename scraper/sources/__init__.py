from .chilepropiedades import Chilepropiedades
from .portalinmobiliario import PortalInmobiliario
from .yapo import Yapo

# Fuentes activas. Para agregar una: crea el módulo, hereda de Source y agrégala aquí.
# Revisadas y descartadas (dic. 2026):
#   - TocToc: su robots.txt bloquea /propiedades/arriendo/ y /resultados/.
#   - Economicos.cl / Propiedades Emol: su robots.txt bloquea a los bots de IA.
#   - Goplaceit, iCasas: agregan avisos de los portales que ya se leen.
#   - Assetplan y otros operadores multifamily: publican en Portal Inmobiliario y Yapo.
SOURCES = {
    PortalInmobiliario.name: PortalInmobiliario,
    Yapo.name: Yapo,
    Chilepropiedades.name: Chilepropiedades,
}
