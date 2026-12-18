# Traducciones CFDI de TU ERP

Los catálogos `es_MX.po` corresponden a los módulos OCA `l10n_mx_cfdi` y
`l10n_mx_cfdi_account` instalados en las bases de TU ERP. Se mantienen aquí
porque el repositorio OCA es una dependencia externa.

Al desplegar TU ERP, copie cada catálogo al directorio `i18n/` del módulo
homónimo en `l10n-mexico` y actualice ambos módulos en las bases existentes.
Las bases nuevas cargan los catálogos durante la instalación de los módulos.

`build_cfdi_es_mx.py` regenera los catálogos a partir de los POT de OCA,
reutiliza traducciones de Odoo para campos compartidos y conserva las
referencias de Odoo necesarias para traducir vistas y campos.
