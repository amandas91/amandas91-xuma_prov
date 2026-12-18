import json
import re
from datetime import timedelta
from odoo import api, fields, http, SUPERUSER_ID
from odoo.http import request
from odoo.modules.registry import Registry
from odoo.exceptions import UserError
from werkzeug.wrappers import Response
from odoo.addons.xas_sw_cfdi.models.common import valid_signature

class CreditsPayment(http.Controller):
    @http.route('/tu-erp/credits/webhook',type='http',auth='none',methods=['POST'],csrf=False,save_session=False)
    def webhook(self,**kwargs):
        payment=request.httprequest.args.get('data.id','')
        if not payment.isdigit() or len(payment)>40:return Response(status=400)
        with Registry('ADMIN_TU_ERP').cursor() as cr:
            env=api.Environment(cr,SUPERUSER_ID,{})
            if 'xas.app.credit.order' not in env:return Response(status=404)
            if not valid_signature(env['xas.sw.order']._webhook_secret(),payment,
                request.httprequest.headers.get('x-request-id',''),request.httprequest.headers.get('x-signature','')):
                return Response(status=401)
            try:
                env['xas.app.credit.order']._reconcile(payment);cr.commit()
            except UserError:return Response(status=503)
        return Response(status=200)
    @http.route('/tu-erp/credits/result',type='http',auth='none',methods=['GET'],save_session=False)
    def result(self,**kwargs):
        response = request.render('xas_app_credits.payment_result', {})
        response.headers.update({'Cache-Control':'no-store','Referrer-Policy':'no-referrer','X-Content-Type-Options':'nosniff'})
        return response

    @http.route('/tu-erp/credits/status',type='http',auth='none',methods=['GET'],save_session=False)
    def status(self, reference='', **kwargs):
        # The unguessable purchase reference is a read-only capability. Browser
        # payment/status/amount parameters never determine the credited balance.
        data={'state':'unknown'}
        if re.fullmatch(r'TUERP-CREDIT-[A-Za-z0-9_-]{32}',reference):
            with Registry('ADMIN_TU_ERP').cursor() as cr:
                env=api.Environment(cr,SUPERUSER_ID,{})
                order=env['xas.app.credit.order'].search([('reference','=',reference)],limit=1)
                if order:
                    if order.state=='pending' and order.last_checked < fields.Datetime.now()-timedelta(seconds=10):
                        order._write_internal({'last_checked':fields.Datetime.now()})
                        try:
                            with cr.savepoint():order.action_reconcile()
                        except UserError:pass  # Retain pending; never invent approval.
                    data={'state':order.state}
                    cr.commit()
        return Response(json.dumps(data),content_type='application/json',headers={'Cache-Control':'no-store','Referrer-Policy':'no-referrer','X-Content-Type-Options':'nosniff'})
