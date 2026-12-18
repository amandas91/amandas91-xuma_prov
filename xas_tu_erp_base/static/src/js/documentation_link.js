/** @odoo-module **/

import { whenReady } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { session } from "@web/session";
import { DocumentationLink } from "@web/views/widgets/documentation_link/documentation_link";

const DEFAULT_DOCUMENTATION_URL = "https://www.analytica.space/contactus";

function getDocumentationUrl() {
    return String(session.tuerp_documentation_url || "").trim() || DEFAULT_DOCUMENTATION_URL;
}

patch(DocumentationLink.prototype, {
    get url() {
        return getDocumentationUrl();
    },
});

function rewriteDocLinks(root = document) {
    const url = getDocumentationUrl();
    root.querySelectorAll("a.o_doc_link").forEach((anchor) => {
        if (anchor.getAttribute("href") !== url) {
            anchor.setAttribute("href", url);
        }
    });
}

whenReady(() => {
    rewriteDocLinks();
    const observer = new MutationObserver((mutations) => {
        for (const mutation of mutations) {
            for (const node of mutation.addedNodes) {
                if (node.nodeType !== Node.ELEMENT_NODE) {
                    continue;
                }
                if (node.matches?.("a.o_doc_link") || node.querySelector?.("a.o_doc_link")) {
                    rewriteDocLinks(node.parentElement || document);
                    return;
                }
            }
        }
    });
    observer.observe(document.body, { childList: true, subtree: true });
});
