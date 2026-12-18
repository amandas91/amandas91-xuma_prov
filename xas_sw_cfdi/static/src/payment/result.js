/* This page only reads verified server state. URL payment statuses are never proof. */
(() => {
    const params = new URLSearchParams(location.search);
    const reference = params.get("reference") || params.get("external_reference") || "";
    const title = document.getElementById("title"), detail = document.getElementById("detail");
    const spinner = document.getElementById("spinner"), back = document.getElementById("return");
    let attempts = 0;
    async function poll() {
        try {
            const response = await fetch(`/tu-erp/sw/payment-result?check=1&reference=${encodeURIComponent(reference)}`, {cache:"no-store", credentials:"omit"});
            if (!response.ok) throw Error();
            const value = await response.json();
            if (value.return_url) { back.href = value.return_url; back.hidden = false; }
            if (value.state === "done") {
                title.textContent = "¡Tu saldo ya está actualizado!";
                detail.textContent = "Los timbres de tu compra ya están acreditados y disponibles para emitir tus comprobantes.";
                document.getElementById("celebration").hidden = false;
                document.getElementById("timer-bar").hidden = false;
                document.getElementById("countdown").hidden = false;
                spinner.hidden = true;
                // No balances or credentials cross origins. The client checks its own server.
                if (window.opener && value.client_origin) {
                    window.opener.postMessage({type:"xas-sw-payment-credited"}, value.client_origin);
                }
                let remaining = 5;
                function finish() {
                    if (--remaining > 0) {
                        document.getElementById("seconds").textContent = remaining;
                        setTimeout(finish, 1000);
                        return;
                    }
                    document.getElementById("countdown").hidden = true;
                    window.close();
                    detail.textContent = "Tu compra está acreditada. Si esta pestaña sigue abierta, vuelve a Mis timbres con el botón.";
                }
                back.onclick = (event) => {
                    if (window.opener && !window.opener.closed && value.client_origin) {
                        event.preventDefault();
                        window.opener.postMessage({type:"xas-sw-payment-credited", open:true}, value.client_origin);
                        window.opener.focus();
                        window.close();
                    }
                };
                setTimeout(finish, 1000);
                return;
            }
            if (value.state === "review") {
                title.textContent = "Tu compra necesita revisión";
                detail.textContent = "Contacta a soporte para revisar esta compra. No necesitas pagar otra vez.";
                spinner.hidden = true; return;
            }
            detail.textContent = value.state === "delivery" ? "Tu pago está confirmado. Estamos habilitando los timbres en tu cuenta." : "Estamos esperando la confirmación del pago y la acreditación. No necesitas pagar otra vez.";
        } catch {
            detail.textContent = "Aún no pudimos confirmar la acreditación. Volveremos a consultar automáticamente; no necesitas pagar otra vez.";
        }
        if (++attempts < 120) setTimeout(poll, 5000);
        else { spinner.hidden = true; title.textContent = "La sincronización está tardando más de lo habitual"; detail.textContent = "Puedes volver a Mis timbres; el proceso continuará en segundo plano. Si no se acredita, contacta a soporte."; }
    }
    if (!/^TUERP-SW-[A-Za-z0-9_-]{20,80}$/.test(reference)) {
        title.textContent = "Vuelve a Mis timbres para consultar tu saldo";
        detail.textContent = "No pudimos identificar esta compra. Consulta el saldo desde tu base; no necesitas pagar otra vez.";
        spinner.hidden = true;
    } else void poll();
})();
