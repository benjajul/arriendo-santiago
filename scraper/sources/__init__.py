from .portalinmobiliario import PortalInmobiliario
from .yapo import Yapo

# Registro de fuentes activas. Para agregar una nueva: crea el módulo, hereda de
# Source y agrégala aquí.
SOURCES = {
    PortalInmobiliario.name: PortalInmobiliario,
    Yapo.name: Yapo,
}
