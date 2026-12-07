const find = id => document.getElementById(id);
const root = find("intelligence");
const source = find("source");
const kinds = ["forecast", "anomalies"];
const charts = new Map();
const number = new Intl.NumberFormat("es-MX", {maximumFractionDigits: 3});
const instant = new Intl.DateTimeFormat("es-MX", {
    timeZone: root.dataset.timezone, day: "2-digit", month: "2-digit", year: "numeric",
    hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23"
});
let loadId = 0;
let allAlerts = [];
let filtered = [];
let page = 0;
const pageSize = 15;

const dateLabel = date => date.split("-").reverse().join("/");
const localParts = value => Object.fromEntries(instant.formatToParts(new Date(value))
    .filter(part => part.type !== "literal").map(part => [part.type, part.value]));
function timestamp(value) {
    const p = localParts(value);
    return `${p.day}/${p.month}/${p.year} ${p.hour}:${p.minute}:${p.second}`;
}
function localDate(value) {
    const p = localParts(value);
    return `${p.year}-${p.month}-${p.day}`;
}

function row(table, values, riskColumn) {
    const tr = table.insertRow();
    values.forEach((value, index) => {
        const td = tr.insertCell();
        td.textContent = value;
        if (index === riskColumn) td.className = `ai-risk ai-risk-${value.toLowerCase()}`;
    });
}

function cards(id, entries) {
    find(id).replaceChildren(...entries.map(([label, value]) => {
        const card = document.createElement("div");
        card.className = "stat-card";
        const title = document.createElement("div");
        title.className = "stat-label";
        title.textContent = label;
        const metric = document.createElement("strong");
        metric.textContent = value;
        card.append(title, metric);
        return card;
    }));
}

function chart(id, type, data, options = {}) {
    charts.get(id)?.destroy();
    charts.delete(id);
    if (typeof Chart === "undefined") return;
    charts.set(id, new Chart(find(id), {
        type, data, options: {responsive: true, maintainAspectRatio: false, ...options}
    }));
}

function metrics(kind, data, details) {
    const values = Object.entries(data.metrics).map(([label, value]) =>
        `${label} ${value == null ? "sin cálculo" : number.format(value)}`);
    find(`${kind}-metrics`).textContent =
        [`Entrenado el ${timestamp(data.trainedAt)} (${root.dataset.timezoneLabel})`, `${number.format(data.records)} registros`, details, ...values].join(" · ");
}

function renderForecast(data) {
    const ordered = [...data.predictions].sort((a, b) => a.count - b.count);
    const total = ordered.reduce((sum, item) => sum + item.count, 0);
    const extrema = item => `${dateLabel(item.date)} · ${number.format(item.count)}`;
    cards("forecast-stats", [
        ["Mayor afluencia", extrema(ordered.at(-1))], ["Menor afluencia", extrema(ordered[0])],
        ["Promedio diario", number.format(total / ordered.length)], ["Total estimado", number.format(total)]
    ]);
    metrics("forecast", data, `${data.trainingDays} días para ajuste final · ${data.evaluationDays} días evaluados`);
    const table = find("forecast-days");
    table.replaceChildren();
    data.predictions.forEach(({date, count}) => {
        const proportion = count / Number(root.dataset.capacity);
        const level = proportion >= 1 ? "Alto" : proportion >= .7 ? "Medio" : "Bajo";
        row(table, [dateLabel(date), number.format(count), level], 2);
    });
    const history = new Map(data.historical.map(item => [item.date, item.count]));
    data.evaluation.forEach(item => history.set(item.date, item.actual));
    const evaluated = new Map(data.evaluation.map(item => [item.date, item.count]));
    const future = new Map(data.predictions.map(item => [item.date, item.count]));
    const dates = [...new Set([...history.keys(), ...future.keys()])].sort();
    chart("forecast-chart", "line", {
        labels: dates.map(dateLabel),
        datasets: [
            {label: "Histórico", data: dates.map(d => history.get(d) ?? null), borderColor: "#14b8a6"},
            {label: "Validación cronológica", data: dates.map(d => evaluated.get(d) ?? null), borderColor: "#a78bfa"},
            {label: "Próximos siete días", data: dates.map(d => future.get(d) ?? null), borderColor: "#fbbf24"}
        ]
    }, {scales: {y: {beginAtZero: true}}});
}

function renderAnomalies(data) {
    allAlerts = data.alerts;
    const worst = allAlerts.some(alert => alert.risk === "Alto") ? "Alto" :
        allAlerts.some(alert => alert.risk === "Medio") ? "Medio" : allAlerts.length ? "Bajo" : "Sin alertas";
    cards("anomalies-stats", [
        ["Anomalías", number.format(allAlerts.length)], ["Riesgo máximo", worst],
        ["Ventanas analizadas", number.format(data.windows)], ["Grupos", number.format(data.clusters)]
    ]);
    metrics("anomalies", data, `${number.format(data.trainingWindows)} ventanas de entrenamiento`);
    const palette = ["#14b8a6", "#818cf8", "#fbbf24"];
    const points = data.points.map(point => ({...point, x: point.attempts, y: point.denied}));
    const datasets = Array.from({length: data.clusters}, (_, index) => ({
        label: `Grupo ${index + 1}`, data: points.filter(p => p.cluster === index && !p.anomaly),
        backgroundColor: palette[index], pointRadius: 5
    }));
    datasets.push({label: "Anomalías", data: points.filter(p => p.anomaly),
        backgroundColor: "#f87171", pointRadius: 5});
    chart("clusters-chart", "scatter", {datasets}, {
        scales: {
            x: {min: 0, ticks: {precision: 0}, title: {display: true, text: "Intentos"}},
            y: {min: 0, ticks: {precision: 0}, title: {display: true, text: "Accesos denegados"}}
        },
        plugins: {tooltip: {callbacks: {
            label: ({raw}) => `${raw.x} intentos · ${raw.y} denegados · ${number.format(raw.count)} ventanas`
        }}}
    });
    filterAlerts();
}

function filterAlerts() {
    const uid = find("alert-uid").value.trim().toUpperCase();
    const risk = find("alert-risk").value;
    const from = find("alert-from").value;
    const to = find("alert-to").value;
    if (from && to && from > to) {
        find("alert-page").textContent = "La fecha inicial debe ser anterior o igual a la final.";
        return;
    }
    filtered = allAlerts.filter(alert => {
        const date = localDate(alert.timestamp);
        return alert.uid.toUpperCase().includes(uid) && (!risk || alert.risk === risk)
            && (!from || date >= from) && (!to || date <= to);
    });
    const counts = new Map();
    filtered.forEach(alert => {
        const day = new Date(`${localDate(alert.timestamp)}T00:00:00Z`);
        day.setUTCDate(day.getUTCDate() - (day.getUTCDay() + 6) % 7);
        const week = day.toISOString().slice(0, 10);
        counts.set(week, (counts.get(week) ?? 0) + 1);
    });
    const weeks = [...counts.keys()].sort();
    chart("alerts-chart", "bar", {labels: weeks.map(dateLabel), datasets: [
        {label: "Alertas por semana", data: weeks.map(week => counts.get(week)), backgroundColor: "#f87171"}
    ]}, {scales: {y: {beginAtZero: true}}});
    page = 0;
    renderAlerts();
}

function renderAlerts() {
    const table = find("alert-rows");
    table.replaceChildren();
    filtered.slice(page * pageSize, (page + 1) * pageSize).forEach(alert =>
        row(table, [timestamp(alert.timestamp), alert.uid, alert.risk, alert.behavior,
            number.format(alert.score), alert.explanation], 2));
    const pages = Math.ceil(filtered.length / pageSize);
    find("alert-page").textContent = pages ? `Página ${page + 1} de ${pages} · ${filtered.length} alertas` : "Sin alertas para estos filtros.";
    find("prev").disabled = page === 0;
    find("next").disabled = page + 1 >= pages;
}

async function request(path, method = "GET") {
    const headers = {[document.querySelector('meta[name="csrf-header"]').content]:
        document.querySelector('meta[name="csrf-token"]').content};
    const response = await fetch(`/intelligence/${path}`, {method, headers});
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || "No se pudo consultar el servicio de IA.");
    return data;
}

async function load(kind, method, id) {
    const result = find(`${kind}-results`);
    const status = find(`${kind}-status`);
    const button = document.querySelector(`[data-train="${kind}"]`);
    button.disabled = true;
    result.hidden = true;
    status.textContent = method === "POST" ? "Entrenando con el historial seleccionado…" : "Consultando resultados…";
    try {
        const data = await request(`models/${source.value}/${kind}`, method);
        if (id !== loadId) return;
        result.hidden = false;
        (kind === "forecast" ? renderForecast : renderAnomalies)(data);
        const expired = kind === "forecast" && data.predictions[0].date <= localDate(new Date());
        status.textContent = [
            expired ? "El horizonte guardado empezó. Entrena de nuevo para actualizar las fechas." : "",
            typeof Chart === "undefined" ? "No se pudo cargar la biblioteca de gráficas." : ""
        ].filter(Boolean).join(" ");
        if (method === "POST") find("service-status").textContent = "Servicio de IA disponible";
    } catch (error) {
        if (id === loadId) {
            result.hidden = true;
            status.textContent = error.message;
        }
    } finally {
        if (id === loadId) button.disabled = false;
    }
}

function refresh() {
    const id = ++loadId;
    find("demo").hidden = source.value !== "demo";
    request("status").then(() => {
        if (id === loadId) find("service-status").textContent = "Servicio de IA disponible";
    }).catch(error => {
        if (id === loadId) find("service-status").textContent = error.message;
    });
    kinds.forEach(kind => load(kind, "GET", id));
}

source.addEventListener("change", refresh);
document.querySelectorAll("[data-train]").forEach(button =>
    button.addEventListener("click", () => load(button.dataset.train, "POST", loadId)));
find("alert-filters").addEventListener("submit", event => { event.preventDefault(); filterAlerts(); });
find("alert-filters").addEventListener("reset", () => setTimeout(filterAlerts, 0));
function refreshModel(kind) {
    if (!document.querySelector(`[data-train="${kind}"]`).disabled) {
        load(kind, "GET", loadId);
    }
}

document.addEventListener("sentinel:update", event => {
    const [type, origin, kind] = event.detail.split(":");
    if (type === "model" && origin === source.value && kinds.includes(kind)) refreshModel(kind);
});
document.addEventListener("sentinel:connected", () => kinds.forEach(refreshModel));
find("prev").addEventListener("click", () => { page--; renderAlerts(); });
find("next").addEventListener("click", () => { page++; renderAlerts(); });
refresh();
