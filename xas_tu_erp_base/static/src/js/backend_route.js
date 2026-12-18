/** @odoo-module **/

import { browser } from "@web/core/browser/browser";
import { router, routerBus } from "@web/core/browser/router";
import { session } from "@web/session";

const prefix = session.tuerp_backend_route_prefix;
const brandedPath = prefix ? `/${prefix}` : false;

if (brandedPath && !session.tuerp_native_support) {
    const originalStateToUrl = router.stateToUrl.bind(router);
    const originalUrlToState = router.urlToState.bind(router);

    const toBrandedUrl = (url) => url.replace(/^\/odoo(?=\/|\?|$)/, brandedPath);
    const toCanonicalUrl = (urlObject) => {
        const mappedUrl = new URL(urlObject.href);
        if (
            mappedUrl.pathname === brandedPath
            || mappedUrl.pathname.startsWith(`${brandedPath}/`)
        ) {
            mappedUrl.pathname = `/odoo${mappedUrl.pathname.slice(brandedPath.length)}`;
        }
        return mappedUrl;
    };

    router.stateToUrl = (state) => toBrandedUrl(originalStateToUrl(state));
    router.urlToState = (urlObject) => originalUrlToState(toCanonicalUrl(urlObject));

    if (
        browser.location.pathname === "/odoo"
        || browser.location.pathname.startsWith("/odoo/")
    ) {
        const visibleUrl = toBrandedUrl(
            `${browser.location.pathname}${browser.location.search}${browser.location.hash}`
        );
        browser.history.replaceState(browser.history.state, "", visibleUrl);
    }

    // Los enlaces HTML que todavía entregue Odoo se incorporan al mismo
    // historial SPA, evitando volver a mostrar /odoo durante la navegación.
    browser.addEventListener("click", (event) => {
        if (event.defaultPrevented || event.target.closest("[contenteditable]")) {
            return;
        }
        const anchor = event.target.closest("a");
        if (!anchor || anchor.target === "_blank") {
            return;
        }
        // Anclas internas (p. ej. pestañas de Ajustes: href="#sale_management").
        // Si las tratamos como navegación SPA, la vista se reinicia y vuelve a Usuarios.
        const rawHref = anchor.getAttribute("href") || "";
        if (rawHref.startsWith("#") || anchor.closest(".settings_tab")) {
            return;
        }
        let url;
        try {
            url = new URL(anchor.href);
        } catch {
            return;
        }
        // Mismo path: solo cambió el hash → no es un cambio de acción.
        if (
            url.pathname === browser.location.pathname
            && url.search === browser.location.search
        ) {
            return;
        }
        if (
            browser.location.host !== url.host
            || !(
                url.pathname === "/odoo"
                || url.pathname.startsWith("/odoo/")
                || url.pathname === brandedPath
                || url.pathname.startsWith(`${brandedPath}/`)
            )
        ) {
            return;
        }
        event.preventDefault();
        const nextState = router.urlToState(url);
        router.pushState(nextState, { sync: true });
        routerBus.trigger("ROUTE_CHANGE");
    });
}
