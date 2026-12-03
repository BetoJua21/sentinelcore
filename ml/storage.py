import os

from pymongo import MongoClient

SOURCES = {"real": "access_logs", "demo": "ai_demo_access_logs"}
RESULTS = "ai_model_results"


def connect():
    client = MongoClient(os.environ["MONGODB_URI"], serverSelectionTimeoutMS=5000)
    return client, client[os.getenv("SENTINEL_MONGODB_DATABASE", "SentinelCoreDB")]
