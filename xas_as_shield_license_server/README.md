# AS Shield · Administración Odoo 19

Este módulo administra licencias en `ADMIN_TU_ERP` y permite preparar entregas manuales en **Licencias AS Shield → Ofuscar módulos**. Los módulos de salida son para Odoo 17 / CPython 3.11 y dependen obligatoriamente de `xas_as_shield_license`.

El generador viene incluido en `xas_generator/as_shield`; no requiere Git ni acceso a GitHub durante su uso. No importa ni ejecuta código del ZIP subido. Los límites son 50 MB comprimidos, 250 MB descomprimidos, 5000 entradas, 100 módulos y 120 segundos de generación.

Configuración de una sola vez, por un técnico:

- Instalar `cryptography` en el Python de Odoo 19.
- Disponer de CPython 3.11 separado del intérprete de Odoo 19. No cambiar el Python del servicio Odoo. Puede gestionarse con [uv](https://docs.astral.sh/uv/guides/install-python/).
- Parámetro `xas_as_shield.python311`: ruta absoluta del ejecutable Python 3.11, accesible al usuario del servicio.
- Parámetro `xas_as_shield.public_url`: URL HTTPS del servicio, por defecto `https://tuerp.analyticaspace.online`.
- Instalar este módulo únicamente en `ADMIN_TU_ERP`. La API selecciona esa base en el servidor, sin aceptar nombres de base de clientes.
- Preservar la clave `xas_as_shield.signing_private_key` al actualizar. Cambiarla exige regenerar las entregas y actualizar los clientes.

El generador compartido se mantiene en MLA `tools/as_shield/src/as_shield`. Para actualizar el addon completo, usar `tools/as_shield/package_admin.py <destino> --update`; incluir todos los archivos exportados en el commit de TU ERP. No copiar sólo el modelo del asistente: faltaría el generador y el cliente empacado.

La generación manual no consume cupos ni crea licencias comerciales. Sólo se asigna un cupo al autorizar una base cliente.
