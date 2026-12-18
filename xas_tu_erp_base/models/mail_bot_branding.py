# -*- coding: utf-8 -*-
################################################################
#
# Author: Analytica Space
# Coder: Giovany Villarreal (giv@analytica.space)
#
################################################################

import base64
import logging
import re

from markupsafe import Markup

from odoo import _, api, models
from odoo.tools.misc import file_open

from odoo.addons.xas_tu_erp_base.branding import CHATBOOT_NAME, get_brand_name

_logger = logging.getLogger(__name__)


def _brand_bot_html(content, brand_name=None):
    """Reemplaza menciones a OdooBot/Odoo en textos del bot."""
    if content is None:
        return content
    brand = brand_name or get_brand_name()
    text = str(content)
    text = text.replace("OdooBot", CHATBOOT_NAME)
    # Frases típicas del tour / bienvenida (EN + ES)
    replacements = [
        (r"Odoo's chat helps employees collaborate efficiently\.",
         "ChatBoot helps employees collaborate efficiently."),
        (r"Los chats de Odoo ayudan a que los empleados colaboren con eficiencia\.",
         "Los chats de ChatBoot ayudan a que los empleados colaboren con eficiencia."),
        (r"Enjoy exploring Odoo!", f"Enjoy exploring {brand}!"),
        (r"¡Disfruta explorando Odoo!", f"¡Disfruta explorando {brand}!"),
        (r"exploring Odoo", f"exploring {brand}"),
        (r"explorando Odoo", f"explorando {brand}"),
    ]
    for pattern, repl in replacements:
        text = re.sub(pattern, repl, text, flags=re.IGNORECASE)
    return Markup(text) if isinstance(content, Markup) else text


class ResUsers(models.Model):
    _inherit = "res.users"

    def _init_odoobot(self):
        """Bienvenida de ChatBoot sin branding Odoo."""
        self.ensure_one()
        odoobot_id = self.env["ir.model.data"]._xmlid_to_res_id("base.partner_root")
        channel = self.env["discuss.channel"]._get_or_create_chat(
            [odoobot_id, self.partner_id.id]
        )
        message = Markup("%s<br/>%s<br/><b>%s</b> <span class=\"o_odoobot_command\">:)</span>") % (
            _("Hello,"),
            _("ChatBoot helps employees collaborate efficiently. I'm here to help you discover its features."),
            _("Try to send me an emoji"),
        )
        channel.sudo().message_post(
            author_id=odoobot_id,
            body=message,
            message_type="comment",
            silent=True,
            subtype_xmlid="mail.mt_comment",
        )
        self.sudo().odoobot_state = "onboarding_emoji"
        return channel

    @api.model
    def _tuerp_rename_chatboot(self):
        """Renombra OdooBot → ChatBoot y limpia mensajes antiguos."""
        bot = self.env.ref("base.partner_root", raise_if_not_found=False)
        if not bot:
            return
        vals = {"name": CHATBOOT_NAME}
        try:
            with file_open("xas_tu_erp_base/static/img/chatboot.png", "rb") as image_file:
                vals["image_1920"] = base64.b64encode(image_file.read())
        except Exception:
            _logger.debug("No se pudo cargar imagen ChatBoot", exc_info=True)
        bot.sudo().write(vals)

        # Actualizar cuerpos de mensajes ya publicados por el bot
        Message = self.env["mail.message"].sudo()
        messages = Message.search([
            ("author_id", "=", bot.id),
            "|",
            ("body", "ilike", "Odoo"),
            ("body", "ilike", "OdooBot"),
        ], limit=500)
        for msg in messages:
            new_body = _brand_bot_html(msg.body, brand_name=get_brand_name(self.env))
            if str(new_body) != str(msg.body or ""):
                msg.write({"body": new_body})
        _logger.info("ChatBoot branding aplicado (%s mensajes)", len(messages))


class MailBot(models.AbstractModel):
    _inherit = "mail.bot"

    def _get_answer(self, channel, body, values, command=False):
        answer = super()._get_answer(channel, body, values, command)
        if not answer:
            return answer
        brand = get_brand_name(self.env)
        if isinstance(answer, list):
            return [_brand_bot_html(a, brand_name=brand) for a in answer]
        return _brand_bot_html(answer, brand_name=brand)
