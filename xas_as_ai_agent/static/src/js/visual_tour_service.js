/** @odoo-module **/
// Coder: Giovany Villarreal (giv@analytica.space)
import { registry } from '@web/core/registry';
import { loadBundle } from '@web/core/assets';
import { session } from '@web/session';
import { rpc } from '@web/core/network/rpc';

registry.category('services').add('xas_visual_tour_recorder', {
    dependencies: ['overlay', 'notification', 'tour_service'],
    start(env, {overlay, notification}) {
        env.bus.addEventListener('WEB_CLIENT_READY', async () => {
            if (!session.xas_help_recording) { return; }
            try {
                await loadBundle('xas_as_ai_agent.recorder');
                const {HelpVisualRecorder} = odoo.loader.modules.get('@xas_as_ai_agent/js/visual_tour_recorder');
                const remove = overlay.add(HelpVisualRecorder, {recording: session.xas_help_recording,
                    onClose: () => { remove(); rpc('/tu-erp/tour-preview/finish', {}).catch(() => {}); }}, {sequence: 99999});
            } catch {
                notification.add('No pudimos abrir el grabador visual. Regresa a administración y vuelve a abrirlo.', {type: 'warning'});
            }
        });
        return {};
    },
});
