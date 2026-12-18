# xas_sw_cfdi_client

Complemento obligatorio de timbrado para bases cliente de TU ERP. Depende del
núcleo `xas_sw_cfdi` y de `xas_tu_erp_base`; se instala automáticamente con este
último. No debe permanecer instalado en la base administradora.

Incluye CSD local, envío de XML firmado al intermediario, compra de bolsas,
validación local de certificados y apertura de la demo aislada. El saldo sigue
siendo central e independiente por base, RFC y ambiente. No replica credenciales
SW ni llaves privadas entre bases.

Configuración: Ajustes → Timbres SW. Compra: Timbres TU ERP → Mis timbres.
Las pruebas usan exclusivamente `xas-tour-preview` y el saldo sandbox central.
Abrir la demo no emite documentos ni consume timbres.

El hook de instalación conserva los identificadores de los campos y vistas que
antes pertenecían al módulo monolítico. Consulte el README del núcleo para el
flujo de reservas, conciliación, seguridad y límites operativos.
