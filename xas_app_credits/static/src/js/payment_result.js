(() => {
    "use strict";
    const title = document.getElementById("payment-title");
    const detail = document.getElementById("payment-detail");
    const status = document.getElementById("payment-status");
    const count = document.getElementById("payment-countdown");
    const help = document.getElementById("payment-help");
    const close = () => {
        window.close();
        help.textContent = "Si esta pestaña permanece abierta, puede cerrarla manualmente. El saldo se actualiza en la ventana original de TU ERP.";
    };
    document.getElementById("payment-close").addEventListener("click", close);
    const reference = new URL(window.location.href).searchParams.get("reference");
    let stopped = false;
    let timer;
    const started = Date.now();
    window.addEventListener("pagehide", () => { stopped = true; clearTimeout(timer); }, { once: true });
    async function poll() {
        try {
            const url = new URL("/tu-erp/credits/status", window.location.origin);
            url.searchParams.set("reference", reference || "");
            const response = await fetch(url, { cache: "no-store", credentials: "omit" });
            if (!response.ok) throw new Error("Status unavailable");
            const result = await response.json();
            if (stopped) return;
            if (result.state === "credited") {
                title.textContent = "¡Sus créditos ya están disponibles!";
                detail.textContent = "Su pago fue confirmado y el saldo se acreditó correctamente. Gracias por su compra.";
                status.textContent = "Esta pestaña se cerrará en 5 segundos.";
                count.hidden = false;
                const deadline = Date.now() + 5000;
                const countdown = () => {
                    if (stopped) return;
                    const remaining = Math.max(0, Math.ceil((deadline - Date.now()) / 1000));
                    count.textContent = String(remaining);
                    if (!remaining) close(); else timer = setTimeout(countdown, 250);
                };
                countdown();
                return;
            }
            if (result.state === "review" || result.state === "unknown") {
                title.textContent = result.state === "review" ? "Su pago requiere revisión" : "No pudimos identificar la compra";
                status.textContent = "Consulte el estado en Mis créditos. Esta pestaña no se cerrará automáticamente.";
                return;
            }
            status.textContent = "Esperando la confirmación del pago. Su saldo se actualizará al validarlo.";
        } catch {
            status.textContent = "La verificación está tardando. Volveremos a intentarlo automáticamente.";
        }
        if (!stopped && Date.now() - started < 120000) timer = setTimeout(poll, 3000);
        else if (!stopped) status.textContent = "El pago aún no está confirmado. Puede regresar a Mis créditos y consultar su estado más adelante.";
    }
    poll();
})();
