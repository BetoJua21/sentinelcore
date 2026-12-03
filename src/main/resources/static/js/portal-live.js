(() => {
    const root = document.querySelector("main[data-live]");
    if (!root) return;

    let reconnectDelay = 1000;
    let socket;
    let reconnectTimer;
    let refreshTimer;
    let refreshing = false;
    let pending = false;
    let stopped = false;

    async function refreshSections() {
        if (refreshing) {
            pending = true;
            return;
        }
        refreshing = true;
        try {
            const response = await fetch(window.location.href, {cache: "no-store"});
            if (!response.ok) return;
            const next = new DOMParser().parseFromString(await response.text(), "text/html");
            root.querySelectorAll("[data-live-section]").forEach(section => {
                const replacement = next.getElementById(section.id);
                if (replacement) section.replaceWith(replacement);
            });
            document.dispatchEvent(new Event("sentinel:sections"));
        } catch {
        } finally {
            refreshing = false;
            if (pending) {
                pending = false;
                queueRefresh();
            }
        }
    }

    function queueRefresh() {
        if (root.dataset.live !== "access") return;
        clearTimeout(refreshTimer);
        refreshTimer = setTimeout(refreshSections, 250);
    }

    function connect() {
        const url = new URL(root.dataset.liveUrl, window.location.href);
        url.protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
        socket = new WebSocket(url);
        socket.addEventListener("open", () => {
            reconnectDelay = 1000;
            queueRefresh();
            document.dispatchEvent(new Event("sentinel:connected"));
        });
        socket.addEventListener("message", ({data}) => {
            if (data === "access") queueRefresh();
            document.dispatchEvent(new CustomEvent("sentinel:update", {detail: data}));
        });
        socket.addEventListener("close", () => {
            if (stopped) return;
            reconnectTimer = setTimeout(connect, reconnectDelay);
            reconnectDelay = Math.min(reconnectDelay * 2, 30000);
        });
        socket.addEventListener("error", () => socket.close());
    }

    window.addEventListener("pagehide", () => {
        stopped = true;
        clearTimeout(reconnectTimer);
        clearTimeout(refreshTimer);
        socket?.close();
    });
    window.addEventListener("pageshow", event => {
        if (event.persisted && stopped) {
            stopped = false;
            connect();
        }
    });
    connect();
})();
