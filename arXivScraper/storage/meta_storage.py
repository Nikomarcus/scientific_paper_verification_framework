import json
import gzip
import os

from utils.paths import topic_dir

def save_meat(paper, topic, pid):
    meta_dir = os.path.join(topic_dir(topic), "meta")

    os.makedirs(meta_dir, exist_ok=True)
    path = os.path.join(meta_dir, f"{pid}.json.gz")

    record = {
        "pid":pid,
        "title":paper['title']
    }

    with gzip.open(path, "wt", encoding='utf-8') as f:
        json.dump(record, f, ensure_ascii=False)