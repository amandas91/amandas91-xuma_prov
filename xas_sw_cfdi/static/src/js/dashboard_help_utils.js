/** Presentation helpers only. No RPC, balances or stamping operations. */
export const SW_KPI_HELP = {
    B2: 'Timbres disponibles: suma de los saldos de clientes que todavía no se consumen ni están reservados. Aplica el ambiente y los filtros Base / RFC.',
    B3: 'Consumidos: timbres confirmados y descontados del saldo de clientes, acumulados desde el inicio. Cancelar un CFDI no devuelve el timbre. Aplica ambiente y Base / RFC.',
    B4: 'Reservados: timbres apartados para solicitudes enviadas a SW cuya confirmación aún está pendiente. Ya no forman parte del saldo disponible; no deben enviarse de nuevo sin conciliación.',
    B5: 'Saldos base + RFC: cantidad de bolsas de saldo registradas para una combinación de base, RFC y ambiente. El mismo RFC en dos bases cuenta como dos saldos.',
    B6: 'Acreditados históricos: suma de los abonos registrados a los clientes. Incluye abonos de pruebas. Es acumulado; no descuenta consumos ni retiros posteriores.',
    B7: 'Retiros de prueba: suma de los ajustes que retiraron saldo demo. Se conservan en el historial y no representan un reembolso de Mercado Pago.',
    B8: 'Pagos por atender: órdenes pagadas pendientes de inventario más órdenes en revisión por reembolso o disputa. Aplica ambiente y Base / RFC.',
    B20: 'Bases cliente instaladas: total de bases donde está instalado el módulo cliente SW, aunque todavía no tengan RFC o saldo. Es global y no cambia con los filtros Base / RFC.',
    B16: 'Compras de los últimos 30 días en MXN: suma del importe de órdenes acreditadas o pagadas pendientes de inventario, según su fecha de creación. Excluye otras monedas y órdenes en revisión. Aplica Base / RFC.',
    B17: 'Timbrados de 30 días: cantidad de solicitudes creadas en los últimos 30 días que ya están confirmadas. Se usa la fecha de creación de la solicitud, no la fecha de la factura.',
    B18: 'Confirmados de 30 días (%) = 100 × solicitudes confirmadas / solicitudes enviadas creadas en los últimos 30 días. No mide errores de validación anteriores al envío a SW.',
    B19: 'Solicitudes por conciliar: cantidad de solicitudes enviadas o inciertas que siguen sin confirmación de SW, sin límite de antigüedad. No es una cantidad adicional de timbres disponibles.',
    B13: 'Disponibilidad de clientes (%) = 100 × disponibles / (disponibles + consumidos + reservados). Rojo: 0–20%; amarillo: más de 20–50%; verde: más de 50%. El círculo marca el porcentaje actual. Aplica Base / RFC.',
    B14: 'Saldo central SW (%) = 100 × disponibles / total asignado a la cuenta central informado por SW. Consulta al abrir o recargar el tablero. Rojo: hasta 20%; amarillo: hasta 50%; verde: más de 50%. No cambia con Base/RFC.',
    B15: 'Disponible para nuevas bolsas = saldo actual de la cuenta central SW menos derechos locales pendientes de respaldo remoto, con mínimo cero. Las bolsas ya entregadas a cuentas hijas no se descuentan otra vez. Las entregas inciertas se apartan conservadoramente.',
};

export function swChartHelp(definition) {
    if (!definition) return '';
    if (definition.type === 'odoo_bar') return 'Consumo mensual: suma de los movimientos de consumo confirmado por mes, según su fecha de registro. Aplica el ambiente seleccionado y los filtros Base / RFC. No incluye reservas pendientes.';
    const source = (definition.keyValue || definition.dataRange || '').replaceAll('$', '');
    return SW_KPI_HELP[source.split('!').pop()] || '';
}

export function swGaugeGeometry(width, height, value) {
    // Match the native Odoo gauge padding and arc geometry; its number stays native.
    if (!(width > 60 && height > 30)) return null;
    const drawHeight = height - 30;
    const gaugeWidth = Math.min(width - 60, 2 * drawHeight);
    const gaugeHeight = gaugeWidth / 2;
    const stroke = gaugeWidth / 6;
    const radius = gaugeHeight - stroke / 2;
    const cx = width / 2;
    const cy = 10 + (drawHeight - gaugeHeight) / 2 + gaugeHeight;
    const point = (ratio) => ({x: cx + radius * Math.cos(Math.PI * (1 + ratio)), y: cy + radius * Math.sin(Math.PI * (1 + ratio))});
    const segment = (a, b, color) => {
        const start = point(a), end = point(b);
        return {color, d: `M ${start.x} ${start.y} A ${radius} ${radius} 0 0 1 ${end.x} ${end.y}`};
    };
    const ratio = Math.max(0, Math.min(1, (Number(value) || 0) / 100));
    return {width, height, stroke: stroke + 0.5, segments: [segment(0, .2, '#e36b68'), segment(.2, .5, '#e7bb56'), segment(.5, 1, '#401BA6')], marker: point(ratio)};
}
