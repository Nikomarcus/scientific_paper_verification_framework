import os
import hashlib
from utils.paths import cache_dir

def _key(url):
    return hashlib.md5(url.encode()).hexdigest() + '.xml'

def get(url):
    path = os.path.join(cache_dir(), _key(url))
    if os.path.exists(path):
        return open(path).read()
    return None

def set(url, data):
    path = os.path.join(cache_dir(), _key(url))
    with open(path, "w", encoding='utf-8') as f:
        f.write(data)