# -*- coding: utf-8 -*-

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

from odoo.addons.l10n_mx_cfdi.services import pac_registry


class CertificateSetupWizard(models.TransientModel):
    _name = 'xas.tuerp.certificate.setup.wizard'
    _description = 'Asistente de timbrado CFDI'

    current_step = fields.Integer(string='Paso actual', default=1, required=True)
    provider = fields.Selection(
        selection=lambda self: pac_registry.provider_selection(),
        string='Proveedor de timbrado (PAC)',
        default='facturama',
        required=True,
    )
    sandbox_mode = fields.Boolean(
        string='Usar ambiente de pruebas',
        default=True,
        help='Actívalo mientras realizas pruebas. Desactívalo para emitir comprobantes reales.',
    )
    pac_user = fields.Char(string='Usuario')
    pac_password = fields.Char(string='Contraseña')
    pac_token = fields.Char(string='Token')
    pac_rfc = fields.Char(string='RFC de la cuenta PAC')
    pac_client_id = fields.Char(string='Identificador de cliente')
    pac_contract = fields.Char(string='Contrato')
    pac_requestor = fields.Char(string='Solicitante')
    pac_country = fields.Char(string='País', default='MX')

    issuer_name = fields.Char(
        string='Nombre del emisor',
        default=lambda self: self.env.company.name,
    )
    fiscal_name = fields.Char(
        string='Razón social',
        default=lambda self: self.env.company.name,
    )
    vat = fields.Char(
        string='RFC',
        default=lambda self: self.env.company.vat,
    )
    zip = fields.Char(
        string='Código postal fiscal',
        default=lambda self: self.env.company.zip,
    )
    tax_regime_id = fields.Many2one(
        'l10n_mx_catalogs.c_regimen_fiscal',
        string='Régimen fiscal',
        default=lambda self: self.env.company.partner_id.tax_regime,
    )

    key_file = fields.Binary(string='Archivo de clave privada', attachment=False)
    key_filename = fields.Char(string='Nombre de la clave')
    key_password = fields.Char(string='Contraseña de la clave privada')
    certificate_file = fields.Binary(string='Archivo del certificado', attachment=False)
    certificate_filename = fields.Char(string='Nombre del certificado')

    def _check_certificate_admin(self):
        if not self.env.user.has_group('base.group_system'):
            raise AccessError(_('Solo un administrador puede configurar el timbrado.'))

    @api.model
    def get_certificate_status(self):
        """Tell the web client whether the current company needs CFDI setup."""
        if (
            self.env.cr.dbname == 'ADMIN_TU_ERP'
            or not self.env.user.has_group('base.group_system')
            or 'l10n_mx_cfdi.issuer' not in self.env.registry.models
        ):
            return {'missing': False}
        issuer = self.env['l10n_mx_cfdi.issuer'].sudo().search([
            ('company_id', '=', self.env.company.id),
            ('registered', '=', True),
            ('certificate_file', '!=', False),
            ('key_file', '!=', False),
        ], limit=1)
        return {'missing': not bool(issuer)}

    @api.model
    def action_open(self):
        self._check_certificate_admin()
        values = {}
        issuer = self.env['l10n_mx_cfdi.issuer'].sudo().search([
            ('company_id', '=', self.env.company.id),
        ], limit=1)
        service = issuer.service_id or self.env['l10n_mx_cfdi.cfdi_service'].sudo().search([
            ('company_ids', 'in', self.env.company.id),
        ], limit=1)
        if service:
            values.update({
                'provider': service.provider,
                'sandbox_mode': service.sandbox_mode,
                'pac_user': service.user,
                'pac_password': service.password,
                'pac_token': service.pac_token,
                'pac_rfc': service.pac_rfc,
                'pac_client_id': service.pac_client_id,
                'pac_contract': service.pac_contrato,
                'pac_requestor': service.pac_requestor,
                'pac_country': service.pac_country,
            })
        if issuer:
            values.update({
                'issuer_name': issuer.name,
                'fiscal_name': issuer.fiscal_name or issuer.name,
                'vat': issuer.vat,
                'zip': issuer.zip,
                'tax_regime_id': issuer.tax_regime.id,
            })
        wizard = self.create(values)
        return wizard._action_reopen()

    def _action_reopen(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Configurar timbrado CFDI'),
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'new',
        }

    @staticmethod
    def _check_extension(filename, expected):
        extension = (filename or '').lower().rsplit('.', 1)[-1]
        if extension != expected:
            raise UserError(_('Selecciona un archivo con extensión .%s.') % expected)

    def _check_pac_credentials(self):
        if self.provider in ('finkok', 'comerciodigital', 'facturama'):
            if not self.pac_user or not self.pac_password:
                raise UserError(_('Escribe el usuario y la contraseña de tu proveedor de timbrado.'))
        elif self.provider == 'diverza':
            if not self.pac_rfc or not self.pac_client_id or not (self.pac_token or self.pac_password):
                raise UserError(_('Diverza requiere RFC, identificador de cliente y token.'))
        elif self.provider == 'prodigia':
            if not self.pac_user or not self.pac_password or not self.pac_contract:
                raise UserError(_('Prodigia requiere usuario, contraseña y contrato.'))
        elif self.provider == 'swsapien':
            if not self.pac_token and not (self.pac_user and self.pac_password):
                raise UserError(_('Escribe el token de SW Sapien o su usuario y contraseña.'))
        elif self.provider == 'mysuite':
            if not self.pac_user or not self.pac_requestor:
                raise UserError(_('MYSuite requiere usuario y solicitante.'))

    def _check_fiscal_data(self):
        # A draft must open before the user has supplied their fiscal details.
        # Enforce completeness at the step boundary and again before activation.
        self.ensure_one()
        missing = [
            self._fields[name].string
            for name in ('issuer_name', 'fiscal_name', 'vat', 'zip', 'tax_regime_id')
            if not (self[name].strip() if isinstance(self[name], str) else self[name])
        ]
        if missing:
            raise UserError(_('Completa los siguientes datos fiscales antes de continuar: %s.') % ', '.join(missing))

    def action_next(self):
        self.ensure_one()
        if self.current_step == 2:
            self._check_pac_credentials()
        elif self.current_step == 3:
            self._check_fiscal_data()
        elif self.current_step == 4:
            if not self.key_file or not self.certificate_file:
                raise UserError(_('Carga la clave privada y el certificado antes de continuar.'))
            self._check_extension(self.key_filename, 'key')
            self._check_extension(self.certificate_filename, 'cer')
            if not self.key_password:
                raise UserError(_('Escribe la contraseña proporcionada al generar tu CSD.'))
        self.current_step = min(self.current_step + 1, 5)
        return self._action_reopen()

    def action_previous(self):
        self.ensure_one()
        self.current_step = max(self.current_step - 1, 1)
        return self._action_reopen()

    def _service_values(self):
        return {
            'name': '%s - %s' % (
                dict(pac_registry.provider_selection())[self.provider],
                self.env.company.name,
            ),
            'provider': self.provider,
            'sandbox_mode': self.sandbox_mode,
            'company_ids': [(6, 0, self.env.company.ids)],
            'user': self.pac_user,
            'password': self.pac_password,
            'pac_token': self.pac_token,
            'pac_rfc': self.pac_rfc,
            'pac_client_id': self.pac_client_id,
            'pac_contrato': self.pac_contract,
            'pac_requestor': self.pac_requestor,
            'pac_country': self.pac_country or 'MX',
        }

    def action_finish(self):
        self.ensure_one()
        self._check_certificate_admin()
        self._check_fiscal_data()
        self._check_pac_credentials()
        if not self.key_file or not self.certificate_file or not self.key_password:
            raise UserError(_('Completa los datos del CSD antes de finalizar.'))
        self._check_extension(self.key_filename, 'key')
        self._check_extension(self.certificate_filename, 'cer')

        with self.env.cr.savepoint():
            mexico = self.env.ref('base.mx')
            company = self.env.company.sudo()
            company.write({
                'name': self.fiscal_name.strip(),
                'vat': self.vat.strip().upper(),
                'zip': self.zip.strip(),
                'country_id': mexico.id,
                # Keep stamping explicit in TU ERP. This exposes the manual
                # "Generar CFDI" action on posted invoices in both sandbox
                # and production environments.
                'l10n_mx_cfdi_auto': False,
            })
            company.partner_id.write({
                'name': self.fiscal_name.strip(),
                'vat': self.vat.strip().upper(),
                'zip': self.zip.strip(),
                'country_id': mexico.id,
                'tax_regime': self.tax_regime_id.id,
            })

            service_model = self.env['l10n_mx_cfdi.cfdi_service'].sudo()
            service = service_model.search([
                ('company_ids', 'in', self.env.company.id),
                ('provider', '=', self.provider),
            ], limit=1)
            if service:
                service.write(self._service_values())
            else:
                service = service_model.create(self._service_values())

            issuer_model = self.env['l10n_mx_cfdi.issuer'].sudo()
            issuer = issuer_model.search([
                ('company_id', '=', self.env.company.id),
                ('vat', '=', self.vat.strip().upper()),
            ], limit=1)
            issuer_values = {
                'name': self.issuer_name,
                'fiscal_name': self.fiscal_name,
                'vat': self.vat.strip().upper(),
                'zip': self.zip.strip(),
                'country_id': self.env.ref('base.mx').id,
                'tax_regime': self.tax_regime_id.id,
                'company_id': self.env.company.id,
                'service_id': service.id,
                'certificate_file': self.certificate_file,
                'key_file': self.key_file,
                'key_password': self.key_password,
                'registered': False,
            }
            if issuer:
                issuer.write(issuer_values)
            else:
                issuer = issuer_model.create(issuer_values)
            issuer.register_issuer()

        return {'type': 'ir.actions.client', 'tag': 'reload'}
