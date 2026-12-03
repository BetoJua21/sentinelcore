import argparse
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
from pymongo import ReplaceOne, ReturnDocument

from storage import SOURCES, connect

ZONE = ZoneInfo("America/Mexico_City")
DAYS = 180
USERS = 200
SEED = 4728


def generate(end):
    rng = np.random.default_rng(SEED)
    for day in pd.date_range(end=end, periods=DAYS):
        volume = round(rng.normal([470, 445, 430, 420, 360, 125, 85][day.day_of_week], 24))
        cards = rng.choice(USERS, size=volume, p=np.linspace(2, 1, USERS) / 300)
        for card in cards:
            hour = float(np.clip(rng.normal(rng.choice([8, 12.8, 17.3], p=[.51, .26, .23]), .8), 6, 21))
            granted = bool(rng.random() > .085)
            unknown = not granted and rng.random() < .35
            uid = f"DEMO-X{rng.integers(12):02d}" if unknown else f"DEMO-{card:03d}"
            yield day, round(hour * 3600), uid, granted, unknown
        if rng.random() < .55:
            uid = f"DEMO-X{rng.integers(12):02d}"
            hour = int(rng.choice([1, 3, 14, 22]))
            for index in range(int(rng.integers(6, 24))):
                yield day, hour * 3600 + index * 11, uid, False, True


def upload(db):
    metadata = db.ai_demo_metadata.find_one_and_update(
        {"_id": "v1"},
        {"$setOnInsert": {"end": (datetime.now(ZONE).date() - timedelta(days=1)).isoformat()}},
        upsert=True, return_document=ReturnDocument.AFTER,
    )
    collection = db[SOURCES["demo"]]
    batch = []
    for index, (day, seconds, uid, granted, unknown) in enumerate(generate(metadata["end"])):
        timestamp = (day + pd.Timedelta(seconds=seconds)).tz_localize(ZONE).tz_convert("UTC")
        message = ("Acceso concedido" if granted else
                   "Acceso denegado: Tarjeta no reconocida." if unknown else
                   "Acceso denegado: Usuario inactivo.")
        doc = {"_id": f"demo-v1-{index}", "timestamp": timestamp.to_pydatetime(),
               "rfidUid": uid, "granted": granted, "message": message}
        batch.append(ReplaceOne({"_id": doc["_id"]}, doc, upsert=True))
        if len(batch) == 1000:
            collection.bulk_write(batch, ordered=False)
            batch.clear()
    if batch:
        collection.bulk_write(batch, ordered=False)
    for start in range(0, USERS, 100):
        db.ai_demo_users.bulk_write([
            ReplaceOne({"_id": f"demo-user-{i}"},
                       {"_id": f"demo-user-{i}", "rfidUid": f"DEMO-{i:03d}",
                        "name": f"Usuario de demostración {i + 1}", "role": "VISITANTE", "active": True},
                       upsert=True)
            for i in range(start, min(start + 100, USERS))
        ], ordered=False)
    verify(db)


def verify(db):
    logs = db[SOURCES["demo"]]
    selection = {"_id": {"$regex": "^demo-v1-"}}
    total = logs.count_documents(selection)
    granted = logs.count_documents({**selection, "granted": True})
    users = db.ai_demo_users.count_documents({"_id": {"$regex": "^demo-user-"}})
    extent = next(logs.aggregate([
        {"$match": selection},
        {"$group": {"_id": {"$dateToString": {"date": "$timestamp", "format": "%Y-%m-%d", "timezone": ZONE.key}},
                    "first": {"$min": "$timestamp"}, "last": {"$max": "$timestamp"}}},
        {"$group": {"_id": None, "days": {"$sum": 1}, "first": {"$min": "$first"}, "last": {"$max": "$last"}}},
    ]), None)
    if total < 50_000 or users != USERS or not extent or extent["days"] != DAYS:
        raise RuntimeError("La carga de demostración está incompleta")
    first, last = (extent[key].replace(tzinfo=ZoneInfo("UTC")).astimezone(ZONE) for key in ("first", "last"))
    if (last.date() - first.date()).days + 1 != DAYS:
        raise RuntimeError("El periodo de demostración está incompleto")
    print(f"{total} accesos, {granted} concedidos, {total - granted} denegados, {users} usuarios.")
    print(f"Periodo CDMX: {first.isoformat()} a {last.isoformat()} ({DAYS} días).")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    client, database = connect()
    with client:
        client.admin.command("ping")
        (verify if args.verify else upload)(database)
