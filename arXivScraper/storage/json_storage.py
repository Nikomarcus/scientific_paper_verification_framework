import json
import os

from utils.paths import jsonl_path

def save_records(records, topic):
    path = jsonl_path(topic)
    os.makedirs(path, exist_ok=True)
    with open(path, "a", encoding='utf-8') as f:
        for record in records:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
            