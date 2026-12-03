
document.addEventListener("DOMContentLoaded", () => {
    const button = document.getElementById("readRfidButton");
    const status = document.getElementById("rfidStatus");
    const input = document.getElementById("rfidUid");

    if (!button || !status || !input) return;

    const waitForScan = () => new Promise(resolve => {
        const check = event => {
            if (event && event.type === "sentinel:update" && event.detail !== "rfid") return;
            clearTimeout(timer);
            document.removeEventListener("sentinel:update", check);
            document.removeEventListener("sentinel:connected", check);
            resolve();
        };
        const timer = setTimeout(check, 2000);
        document.addEventListener("sentinel:update", check);
        document.addEventListener("sentinel:connected", check);
    });

    button.addEventListener("click", async () => {
        button.disabled = true;
        status.textContent = "Esperando tarjeta RFID...";

        try {
            const startResponse = await fetch(
                "/api/rfid/registration/start",
                {
                    method: "POST",
                    headers: {
                        [document.querySelector('meta[name="csrf-header"]').content]:
                            document.querySelector('meta[name="csrf-token"]').content
                    }
                }
            );

            if (!startResponse.ok) {
                throw new Error("No se pudo iniciar la lectura");
            }

            const { sessionId } = await startResponse.json();

            let captured = false;

            for (let attempt = 0; attempt < 30; attempt++) {
                await waitForScan();

                const response = await fetch(
                    `/api/rfid/registration/status?sessionId=${encodeURIComponent(sessionId)}`
                );

                if (!response.ok) break;

                const result = await response.json();

                if (result.status === "CAPTURED") {
                    input.value = result.uid;
                    status.textContent = "Tarjeta detectada correctamente";
                    captured = true;
                    break;
                }
            }

            if (!captured) {
                status.textContent = "Tiempo de lectura agotado";
            }
        } catch (error) {
            status.textContent = error.message;
        } finally {
            button.disabled = false;
        }
    });
});
