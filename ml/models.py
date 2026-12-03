from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.compose import ColumnTransformer
from sklearn.decomposition import PCA
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, r2_score, root_mean_squared_error, silhouette_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from threadpoolctl import threadpool_limits

SEED = 4728


class InsufficientData(ValueError):
    pass


def clean(records, zone):
    fields = ["timestamp", "rfidUid", "granted", "message"]
    data = pd.DataFrame.from_records(records, columns=fields)
    data["timestamp"] = pd.to_datetime(data["timestamp"], utc=True, errors="coerce")
    data = data.dropna(subset=["timestamp", "rfidUid", "granted"]).copy()
    data = data.loc[data.rfidUid.map(lambda uid: isinstance(uid, str) and bool(uid.strip())).astype(bool)]
    data = data[data.granted.isin([True, False])].copy()
    data["local"] = data.timestamp.dt.tz_convert(zone)
    data["unknown"] = ~data.granted.astype(bool) & data.message.astype("string").fillna("").str.contains(
        "tarjeta no reconocida", case=False, regex=False
    )
    return data.sort_values("timestamp")


def forecast_row(day, known, origin):
    lag = known.get(day - timedelta(days=1))
    history = [known[previous] for lag_days in range(1, 8)
               if (previous := day - timedelta(days=lag_days)) in known]
    average = float(np.mean(history)) if history else None
    weekday = day.weekday()
    return {"weekday": 0 if weekday == 5 else weekday, "month": day.month, "weekend": int(weekday >= 5),
            "trend": (day - origin).days, "recent": average,
            "lag": lag if lag is not None else average}


def forecast(data, zone):
    today = datetime.now(zone).date()
    daily = data.assign(day=data.local.dt.date).groupby("day").granted.sum()
    observed = {day: int(count) for day, count in daily.items() if day < today}
    if len(observed) < 28:
        raise InsufficientData("Se requieren al menos 28 días completos con actividad registrada.")
    days = sorted(observed)
    origin = days[0]
    cut = int(len(days) * .8)
    categorical = ["weekday", "month"]
    numeric = ["weekend", "trend", "recent", "lag"]

    def fit(training_days):
        rows = pd.DataFrame(forecast_row(day, observed, origin) for day in training_days)
        fallback = float(np.mean([observed[day] for day in training_days]))
        transform = ColumnTransformer(
            [("calendar", OneHotEncoder(drop="first", handle_unknown="ignore", sparse_output=False), categorical)],
            remainder="passthrough",
        )
        model = make_pipeline(transform, LinearRegression())
        available = rows["recent"].notna()
        if available.sum() < 14:
            raise InsufficientData("Faltan días con actividad suficientemente cercana para calcular rezagos.")
        targets = pd.Series([observed[d] for d in training_days])
        model.fit(rows.loc[available, categorical + numeric], targets[available])
        return model, fallback

    def predict(model, fallback, targets, known):
        known = dict(known)
        results = []
        for day in targets:
            row = pd.DataFrame([forecast_row(day, known, origin)])[categorical + numeric].fillna(fallback)
            value = max(0, round(float(model.predict(row)[0])))
            known[day] = value
            results.append({"date": day.isoformat(), "count": value})
        return results

    fit_days, holdout = days[:cut], days[cut:]
    model, fallback = fit(fit_days)
    validation = predict(model, fallback, holdout, {day: observed[day] for day in fit_days})
    expected, predicted = [observed[day] for day in holdout], [row["count"] for row in validation]
    metrics = {"MAE": float(mean_absolute_error(expected, predicted)),
               "RMSE": float(root_mean_squared_error(expected, predicted)),
               "R²": float(r2_score(expected, predicted)) if len(set(expected)) > 1 else None}
    model, fallback = fit(days)
    future = predict(model, fallback, [today + timedelta(days=i) for i in range(8)], observed)[1:]
    return {"metrics": metrics, "trainingDays": len(days), "evaluationDays": len(holdout),
            "predictions": future, "historical": [
                {"date": day.isoformat(), "count": observed[day]} for day in days[-60:]
            ], "evaluation": [{**row, "actual": actual} for row, actual in zip(validation, expected)]}


def anomaly_windows(data, zone):
    data = data.assign(window=data.timestamp.dt.floor("15min"))
    data["gap"] = data.groupby(["rfidUid", "window"]).timestamp.diff().dt.total_seconds()
    grouped = data.groupby(["window", "rfidUid"], as_index=False).agg(
        granted=("granted", "sum"), attempts=("granted", "size"), unknown=("unknown", "sum"),
        gap=("gap", "mean"),
    )
    local = grouped.window.dt.tz_convert(zone)
    hour = local.dt.hour + local.dt.minute / 60
    weekday = local.dt.dayofweek
    grouped = grouped.assign(
        denied=grouped.attempts - grouped.granted, gap=grouped.gap.fillna(900),
        denied_ratio=1 - grouped.granted / grouped.attempts,
        hour_sin=np.sin(hour * np.pi / 12), hour_cos=np.cos(hour * np.pi / 12),
        week_sin=np.sin(weekday * 2 * np.pi / 7), week_cos=np.cos(weekday * 2 * np.pi / 7),
    )
    return grouped


def explain(row, differences):
    if row.unknown >= 3:
        return "Tarjeta desconocida", f"{row.unknown} intentos con tarjeta no reconocida en 15 minutos."
    if row.denied >= 3:
        return "Ráfaga de rechazos", f"{row.denied} rechazos de {row.attempts} intentos en 15 minutos."
    features = {
        "attempts": "frecuencia de intentos", "granted": "cantidad de accesos concedidos",
        "denied": "cantidad de rechazos", "unknown": "cantidad de intentos con tarjeta desconocida",
        "denied_ratio": "proporción de rechazos", "gap": "tiempo entre intentos",
        "hour_sin": "hora del día", "hour_cos": "hora del día",
        "week_sin": "día de la semana", "week_cos": "día de la semana",
    }
    feature = max(differences, key=differences.get)
    return "Patrón poco frecuente", f"La variable con mayor diferencia respecto al centroide es {features[feature]}."


@threadpool_limits.wrap(limits=2)
def anomalies(data, zone):
    windows = anomaly_windows(data, zone)
    if len(windows) < 40:
        raise InsufficientData("Se requieren al menos 40 ventanas con intentos de acceso.")
    features = ["attempts", "granted", "denied", "unknown", "denied_ratio", "gap",
                "hour_sin", "hour_cos", "week_sin", "week_cos"]
    boundary = windows.window.iloc[int(len(windows) * .75)]
    training = windows.loc[windows.window < boundary, features]
    if len(training) < 25 or len(training.drop_duplicates()) < 3:
        raise InsufficientData("Faltan ventanas históricas con patrones variados.")
    scaler = StandardScaler().fit(training)
    baseline = scaler.transform(training)
    values = scaler.transform(windows[features])
    rng = np.random.default_rng(SEED)
    sample = rng.choice(len(baseline), min(1800, len(baseline)), replace=False)
    candidates = []
    for count in range(2, min(5, len(training.drop_duplicates()) - 1) + 1):
        model = KMeans(n_clusters=count, n_init=10, random_state=SEED).fit(baseline)
        labels = model.labels_[sample]
        if 1 < len(set(labels)) < len(sample):
            candidates.append((float(silhouette_score(baseline[sample], labels)), model))
    if not candidates:
        raise InsufficientData("Los datos no permiten evaluar una agrupación estable.")
    silhouette, model = max(candidates, key=lambda item: item[0])
    labels = model.predict(values)
    distances = np.linalg.norm(values - model.cluster_centers_[labels], axis=1)
    reference = np.linalg.norm(baseline - model.cluster_centers_[model.labels_], axis=1)
    threshold = max(float(np.quantile(reference, .98)), 1e-6)
    alerts = []
    for index in np.flatnonzero(distances > threshold):
        row = windows.iloc[index]
        score = float(distances[index] / threshold)
        differences = dict(zip(features, np.abs(values[index] - model.cluster_centers_[labels[index]])))
        behavior, explanation = explain(row, differences)
        alerts.append({"timestamp": row.window.isoformat(), "uid": row.rfidUid, "behavior": behavior,
                       "explanation": explanation, "score": score,
                       "risk": "Alto" if score >= 2 else "Medio" if score >= 1.35 else "Bajo"})
    projection = PCA(n_components=2).fit(baseline)
    points = rng.choice(len(values), min(1000, len(values)), replace=False)
    coordinates = projection.transform(values[points])
    return {"metrics": {"Silhouette": silhouette, "Inercia": float(model.inertia_),
                        "Umbral de distancia": threshold},
            "trainingWindows": len(training), "windows": len(windows), "clusters": model.n_clusters,
            "alerts": alerts[::-1], "points": [
                {"x": float(x), "y": float(y), "cluster": int(labels[index]),
                 "anomaly": bool(distances[index] > threshold)}
                for index, (x, y) in zip(points, coordinates)
            ]}


def train(records, zone_name, kind):
    zone = ZoneInfo(zone_name)
    data = clean(records, zone)
    if data.empty:
        raise InsufficientData("No hay registros válidos en el origen seleccionado.")
    result = (forecast if kind == "forecast" else anomalies)(data, zone)
    return {**result, "trainedAt": datetime.now(timezone.utc).isoformat(), "records": len(data),
            "timezone": zone_name}
