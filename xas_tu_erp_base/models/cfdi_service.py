import base64
import binascii

from odoo import _, models
from odoo.exceptions import UserError
from odoo.addons.l10n_mx_cfdi.services import cfdi_normalize


class CFDIService(models.Model):
    _inherit = 'l10n_mx_cfdi.cfdi_service'

    def upload_issuer_csd(self, issuer):
        self.ensure_one()
        try:
            return super().upload_issuer_csd(issuer)
        except UserError as exc:
            if self.provider != 'facturama' or 'ya existe un csd asociado a este rfc' not in str(exc).lower():
                raise
        # Never delete or replace a remotely registered CSD on a retry.
        self._get_csd_signer(issuer)
        try:
            remote = self._get_pac().get_csd(issuer.vat.strip().upper())
        except Exception:
            raise UserError(_('El CSD ya existe, pero no fue posible consultarlo. Revisa la conexión y las credenciales e intenta nuevamente.')) from None
        return self._verify_existing_csd(issuer, remote)

    def _verify_existing_csd(self, issuer, remote):
        local_certificate = cfdi_normalize.decode_binary_field(issuer.certificate_file)
        try:
            remote_certificate = base64.b64decode(remote['Certificate'], validate=True)
            same_rfc = remote['Rfc'].strip().upper() == issuer.vat.strip().upper()
        except (KeyError, TypeError, ValueError, AttributeError, binascii.Error):
            raise UserError(_('No fue posible verificar el certificado registrado. No se ha reemplazado ni eliminado ningún CSD.')) from None
        if not same_rfc or not remote_certificate or remote_certificate != local_certificate:
            raise UserError(_('Ya existe un CSD para este RFC, pero no coincide con el certificado cargado. Selecciona el mismo certificado registrado o solicita una revisión antes de reemplazarlo.'))
        # Do not propagate the remote private key or password to callers.
        return {'Rfc': remote['Rfc']}
