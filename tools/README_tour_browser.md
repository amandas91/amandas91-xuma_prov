# Comprobación de recorridos en navegador

La acción de IA prepara una propuesta y la encola sin reemplazar el recorrido
anterior. `tuerp-tour-browser.service` consume una sola propuesta a la vez.
El proceso abre Chromium con sandbox habilitado, una sesión temporal de cinco
minutos del revisor y el origen HTTPS exacto de la base aislada configurada.

Se comprueban los pasos en orden: menús y Nuevo se pulsan; los campos se
inspeccionan sin rellenar. Un atributo del FormController identifica el modelo
real del formulario. Se exige un único control visible y habilitado. La política
de red permite lecturas RPC concretas y bloquea guardados, confirmaciones,
acciones de servidor, descargas, WebSockets y conexiones a otros orígenes.
No se guardan cookies, tokens ni valores de campos en la evidencia.

Si un control falla, se devuelve a la IA el paso fallido y los identificadores
de menús visibles; hay como máximo una corrección y una segunda prueba desde
una sesión nueva. Si no supera la comprobación, se conserva el recorrido anterior.
Los procesos tienen límite de 240 segundos y el servicio limita CPU y memoria.
Una comprobación interrumpida se marca fallida después de 15 minutos.

Sólo un recorrido completo recibe «Validado en demo» y se convierte en borrador.
Nunca se marca automáticamente la casilla de comprobación humana ni se aprueba.
Cambiar la solución o sus pasos invalida la evidencia. La prueba cubre navegación,
visibilidad y modelo con el usuario revisor; no garantiza otros permisos, datos,
personalizaciones ni el resultado funcional de guardar una operación.

## Instalación

Instalar Playwright/Chromium en un virtualenv **separado** del entorno de Odoo.
La unidad systemd señala ese Python con `XAS_BROWSER_PYTHON` y el directorio
de navegadores mediante `PLAYWRIGHT_BROWSERS_PATH`. No desactivar el sandbox
de Chromium para resolver fallos de instalación.

El entorno desplegado utiliza Playwright 1.64.0. Los binarios están en
`/opt/tuerp-tour-browsers`, con todos los componentes de la ruta propiedad de
root y sin permisos de escritura para el servicio. No basta proteger sólo el
último directorio si un padre es reemplazable por el usuario de TU ERP.
El perfil `tuerp-tour-chromium.apparmor` habilita namespaces exclusivamente para
Chromium headless v1248 en esa ruta. Esta excepción requiere autorización
específica: no confina adicionalmente ese ejecutable con AppArmor, pero conserva
su sandbox de Chromium y no cambia `apparmor_restrict_unprivileged_userns` global.

Actualizar `xas_as_ai_agent` en cada base que lo tenga instalado antes de iniciar
el servicio. La demo debe mantener `is_tour_sandbox=True`, crons desactivados y el
usuario interno `xas-tour-reviewer`. El servicio se conecta únicamente a
ADMIN_TU_ERP para la cola. No ejecutar el servicio sobre copias con preguntas
reales que deban conservarse sin cambios.

Pruebas: `test_tour_browser_policy.py` no necesita servidor; los scripts
`test_tour_browser_queue.py`, `test_guided_tour.py` y `test_visual_tour.py`
requieren clones desechables. Sus resultados simulados son sólo pruebas
unitarias y no deben presentarse como evidencia de ejecución real.
