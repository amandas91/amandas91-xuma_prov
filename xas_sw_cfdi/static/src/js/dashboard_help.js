/** @odoo-module **/
import { patch } from '@web/core/utils/patch';
import { useService } from '@web/core/utils/hooks';
import { useEffect, useState } from '@odoo/owl';
import { components } from '@odoo/o-spreadsheet';
import { swChartHelp, swGaugeGeometry } from './dashboard_help_utils';

function isSw(model) {
    return model.getters.getSheetIds().includes('sw_summary');
}

patch(components.FigureComponent.prototype, {
    setup() {
        super.setup();
        this.swHelpNotification = useService('notification');
    },
    get swKpiHelp() {
        if (!isSw(this.env.model) || this.props.figureUI.tag !== 'chart') return '';
        const id = this.env.model.getters.getChartIdFromFigureId(this.props.figureUI.id);
        return swChartHelp(this.env.model.getters.getChartDefinition(id));
    },
    showSwKpiHelp(event) {
        event.stopPropagation();
        this.swHelpNotification.add(this.swKpiHelp, {title: 'Cómo se calcula este indicador', type: 'info'});
    },
});

patch(components.GaugeChartComponent.prototype, {
    setup() {
        super.setup();
        this.swGaugeSize = useState({width: 0, height: 0});
        useEffect(() => {
            if (!isSw(this.env.model)) return;
            const element = this.canvas.el;
            if (!element) return;
            const measure = () => {
                const rect = element.getBoundingClientRect();
                this.swGaugeSize.width = rect.width;
                this.swGaugeSize.height = rect.height;
            };
            const observer = new ResizeObserver(measure);
            observer.observe(element);
            measure();
            return () => observer.disconnect();
        }, () => [this.canvas.el]);
    },
    get swGaugeFace() {
        if (!isSw(this.env.model)) return null;
        return swGaugeGeometry(this.swGaugeSize.width, this.swGaugeSize.height, this.runtime.gaugeValue?.value);
    },
});
