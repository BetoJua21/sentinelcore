from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, r2_score, silhouette_score
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

SEED = 4728


class InsufficientData(ValueError):
    pass


def clean(records, zone):
    fields = ["timestamp", "rfidUid", "granted", "message"]
    data = pd.DataFrame.from_records(records, columns=fields)
    data["timestamp"] = pd.to_datetime(data["timestamp"], utc=True, errors="coerce")
    data = data.dropna(subset=["timestamp", "rfidUid", "granted"])
    valid_uid = data.rfidUid.map(lambda uid: isinstance(uid, str) and bool(uid.strip()))
    data = data.loc[valid_uid.astype(bool) & data.granted.isin([True, False])].copy()
    data["granted"] = data.granted.astype(bool)
    data["local"] = data.timestamp.dt.tz_convert(zone)
    return data


def calendar_features(days, first_day):
    weekdays = pd.Categorical([day.weekday() for day in days], categories=range(7))
    features = pd.get_dummies(weekdays, prefix="weekday", drop_first=True, dtype=int)
    features["weeks"] = [(day - first_day).days / 7 for day in days]
    return features


def predict_counts(model, features):
    return np.maximum(0, np.rint(model.predict(features))).astype(int).tolist()


def forecast(data, zone):
    today = datetime.now(zone).date()
    daily = data.groupby(data.local.dt.date).granted.sum()
    daily = daily.loc[daily.index < today]
    if len(daily) < 28:
        raise InsufficientData("Se requieren al menos 28 días completos con actividad registrada.")

    days = daily.index.tolist()
    features = calendar_features(days, days[0])
    cut = int(len(days) * .8)
    model = LinearRegression().fit(features.iloc[:cut], daily.iloc[:cut])
    actual = daily.iloc[cut:].tolist()
    estimated = predict_counts(model, features.iloc[cut:])
    metrics = {
        "MAE": float(mean_absolute_error(actual, estimated)),
        "R²": float(r2_score(actual, estimated)) if len(set(actual)) > 1 else None,
    }

    model.fit(features, daily)
    future_days = [today + timedelta(days=offset) for offset in range(1, 8)]
    future_counts = predict_counts(model, calendar_features(future_days, days[0]))
    return {
        "metrics": metrics,
        "trainingDays": len(days),
        "evaluationDays": len(actual),
        "predictions": [{"date": day.isoformat(), "count": count}
                        for day, count in zip(future_days, future_counts)],
        "historical": [{"date": day.isoformat(), "count": int(count)}
                       for day, count in daily.tail(60).items()],
        "evaluation": [{"date": day.isoformat(), "actual": observed, "count": estimate}
                       for day, observed, estimate in zip(days[cut:], actual, estimated)],
    }


def anomaly_windows(data):
    denied = ~data.granted
    unknown = denied & data.message.astype("string").fillna("").str.contains(
        "tarjeta no reconocida", case=False, regex=False
    )
    return data.assign(window=data.timestamp.dt.floor("15min"), denied=denied, unknown=unknown).groupby(
        ["window", "rfidUid"], as_index=False
    ).agg(attempts=("granted", "size"), denied=("denied", "sum"), unknown=("unknown", "sum"))


def describe_alert(window, distance, threshold):
    score = distance / threshold
    behavior = "Patrón poco frecuente"
    if window.unknown >= 3:
        behavior = "Tarjeta desconocida"
    elif window.denied >= 3:
        behavior = "Ráfaga de rechazos"
    return {
        "timestamp": window.window.isoformat(),
        "uid": window.rfidUid,
        "behavior": behavior,
        "explanation": (f"{window.attempts} intentos y {window.denied} denegados en 15 minutos. "
                        f"Distancia al centro: {distance:.2f}. Umbral: {threshold:.2f}."),
        "score": float(score),
        "risk": "Alto" if score >= 2 else "Medio" if score >= 1.35 else "Bajo",
    }


def measure_silhouette(training, groups):
    sample = np.random.default_rng(SEED).choice(len(training), min(1800, len(training)), replace=False)
    labels = groups[sample]
    if 1 < len(set(labels)) < len(sample):
        return float(silhouette_score(training[sample], labels))
    return None


@threadpool_limits.wrap(limits=2)
def anomalies(data):
    windows = anomaly_windows(data)
    if len(windows) < 40:
        raise InsufficientData("Se requieren al menos 40 ventanas con intentos de acceso.")

    features = windows[["attempts", "denied"]]
    cutoff = windows.window.iloc[int(len(windows) * .75)]
    training = features.loc[windows.window < cutoff]
    if len(training) < 25 or len(training.drop_duplicates()) < 3:
        raise InsufficientData("Se requieren al menos 25 ventanas de ajuste y 3 combinaciones distintas.")

    scaler = StandardScaler().fit(training)
    scaled_training = scaler.transform(training)
    model = KMeans(n_clusters=3, n_init=10, random_state=SEED).fit(scaled_training)
    training_distances = model.transform(scaled_training).min(axis=1)
    threshold = max(float(np.quantile(training_distances, .98)), 1e-6)

    distances_to_centers = model.transform(scaler.transform(features))
    clusters = distances_to_centers.argmin(axis=1)
    distances = distances_to_centers.min(axis=1)
    unusual = distances > threshold
    alerts = [describe_alert(windows.iloc[index], distances[index], threshold)
              for index in np.flatnonzero(unusual)[::-1]]
    points = (features.assign(cluster=clusters, anomaly=unusual)
              .groupby(["attempts", "denied", "cluster", "anomaly"])
              .size().reset_index(name="count"))

    return {
        "metrics": {"Silhouette": measure_silhouette(scaled_training, model.labels_)},
        "threshold": threshold,
        "trainingWindows": len(training),
        "windows": len(windows),
        "clusters": model.n_clusters,
        "alerts": alerts,
        "points": points.to_dict("records"),
    }


def train(records, zone_name, kind):
    zone = ZoneInfo(zone_name)
    data = clean(records, zone)
    if data.empty:
        raise InsufficientData("No hay registros válidos en el origen seleccionado.")
    result = forecast(data, zone) if kind == "forecast" else anomalies(data)
    return {**result, "trainedAt": datetime.now(timezone.utc).isoformat(), "records": len(data),
            "timezone": zone_name}
