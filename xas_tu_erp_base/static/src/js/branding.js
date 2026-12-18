/** @odoo-module **/

import { session } from "@web/session";


export function getBrandName() {
    const brand = String(session.tuerp_brand_name || "").trim();
    return !brand || brand.toLowerCase() === "odoo" ? "TU ERP" : brand;
}
