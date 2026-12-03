const form = document.querySelector("#password-form");
const result = document.querySelector("#password-result");
form.addEventListener("submit", async event => {
    event.preventDefault();
    const button = form.querySelector("button");
    button.disabled = true;
    try {
        const response = await fetch(form.action, {
            method: "POST",
            body: new URLSearchParams(new FormData(form))
        });
        result.className = response.ok ? "access-granted" : "access-denied";
        result.textContent = response.ok || response.status === 400
            ? await response.text() : "No fue posible cambiar la contraseña.";
        if (response.ok) form.reset();
    } catch {
        result.className = "access-denied";
        result.textContent = "No fue posible contactar al servidor.";
    } finally {
        button.disabled = false;
    }
});
