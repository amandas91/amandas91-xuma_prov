/** @odoo-module **/
// Coder: Giovany Villarreal (giv@analytica.space)
// Sólo metadatos del control: nunca lee valores escritos en formularios.
export function captureHelpControl(target, model) {
    if (target.closest('.o_dialog')) { return null; }
    const sidebar = target.closest('.modern_sidebar_item[data-menu]');
    const menu = target.closest('[data-menu-xmlid]');
    if (sidebar || menu) {
        const element = sidebar || menu;
        const attribute = sidebar ? 'data-menu' : 'data-menu-xmlid';
        const id = element.getAttribute(attribute);
        if (!/^[a-zA-Z0-9_.]+$/.test(id)) { return null; }
        return {trigger: `${sidebar ? '.modern_sidebar_item' : ''}[${attribute}="${id}"]`,
            content: `Abre ${element.textContent.trim().replace(/\s+/g, ' ')}.`, run: 'click', tooltip_position: 'bottom'};
    }
    if (target.closest('.o_list_button_add') || target.closest('.o-kanban-button-new')) {
        return {trigger: target.closest('.o_list_button_add') ? '.o_list_button_add' : '.o-kanban-button-new', content: 'Pulsa Nuevo para abrir el formulario.',
            run: 'click', tooltip_position: 'bottom'};
    }
    const field = target.closest('.o_form_view .o_field_widget[name]');
    if (field && /^[a-z][a-z0-9_.]{0,100}$/.test(model || '')) {
        const name = field.getAttribute('name');
        if (!/^[a-zA-Z0-9_]+$/.test(name)) { return null; }
        const inputId = field.querySelector?.('input, textarea, select')?.id;
        const label = inputId && field.closest('.o_form_view')?.querySelector(
            `label[for="${CSS.escape(inputId)}"]`)?.textContent?.trim();
        return {trigger: `.o_form_view .o_field_widget[name="${name}"]`,
            content: `Completa el campo ${label || name}. Puedes editar esta instrucción.`,
            run: 'edit', tooltip_position: 'bottom', xas_target_model: model};
    }
    return null;
}
