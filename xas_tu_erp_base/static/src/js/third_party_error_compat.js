/** @odoo-module **/

import { registry } from "@web/core/registry";


/**
 * Browser extensions execute inside the page and some of them throw errors
 * from their own chrome-extension:// scripts.  They must not open Odoo's
 * business error dialog or prevent the web client from finishing its startup.
 * Errors produced by Odoo/TU ERP keep flowing to the standard handlers.
 */
function thirdPartyExtensionErrorHandler(env, uncaughtError, originalError) {
    const errorEvent = uncaughtError.event || originalError?.errorEvent;
    const filename = errorEvent?.filename || "";
    const stack = [
        originalError?.stack,
        uncaughtError.traceback,
    ].filter(Boolean).join("\n");

    if (!filename.startsWith("chrome-extension://") && !stack.includes("chrome-extension://")) {
        return false;
    }

    errorEvent?.preventDefault();
    return true;
}

registry.category("error_handlers").add(
    "xasThirdPartyExtensionErrorHandler",
    thirdPartyExtensionErrorHandler,
    { sequence: 1 }
);
