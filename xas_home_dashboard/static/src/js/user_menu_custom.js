/** @odoo-module **/


import { patch } from "@web/core/utils/patch";
import { UserMenu } from "@web/webclient/user_menu/user_menu";
import { session } from "@web/session";


// Parchear el UserMenu para modificar los elementos
patch(UserMenu.prototype, {
    
    /**
     * Sobrescribir getElements() para filtrar items no deseados
     */
    getElements() {
        
        // Obtener elementos originales
        const elements = super.getElements();
        if (session.tuerp_native_support) {
            return elements;
        }
        
        
        // IDs de elementos a ocultar
        const hideIds = [
            'shortcuts',      // Shortcuts
            'account',        // Mi cuenta de Odoo.com
            'install_pwa',    // Instalar aplicación
            'pwa',           // PWA alternativo
        ];
        
        // Filtrar elementos
        const filteredElements = elements.map(element => {
            // Si el ID está en la lista de ocultar, marcar como hide
            if (hideIds.includes(element.id)) {
                return { ...element, hide: true };
            }
            
            // Modificar el enlace de "support" o "documentation" (Ayuda)
            if (element.id === 'support' || element.id === 'documentation') {
                return {
                    ...element,
                    href: 'https://www.analytica.space/ayuda',
                    callback: () => {
                        window.open('https://www.analytica.space/ayuda', '_blank');
                    }
                };
            }
            
            return element;
        });
        
        return filteredElements;
    }
    
});
