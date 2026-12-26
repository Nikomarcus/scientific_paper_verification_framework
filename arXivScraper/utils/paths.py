import os
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

#1 Topic DIR
def topic_dir(topic):
    path = os.path.join(BASE, "data", topic)
    os.makedirs(path, exist_ok=True)
    return path

#2 Directory to save sources
def source_dir(topic):
    path = os.path.join(topic_dir(topic), "sources")
    os.makedirs(path, exist_ok=True)
    return path

#3 Saving the paper latex from the source
def latex_dir(topic):
    path = os.path.join(topic_dir(topic), "latex")
    os.makedirs(path, exist_ok=True)
    return path


#4 Datset Directory
def dataset_dir(topic):
    path = os.path.join(topic_dir(topic), "dataset")
    os.makedirs(path, exist_ok=True)
    return path

def jsonl_path(topic):
    path = os.path.join(topic_dir(topic), "records")
    os.makedirs(path, exist_ok=True)
    return path

#5 Index Directory
def index_path(topic):
    return os.path.join(topic_dir(topic), "index.json")

#6 Extracted Source
def extracted_dir(topic):
    path = os.path.join(topic_dir(topic), "extracted")
    os.makedirs(path, exist_ok=True)
    return path

#7 Cache Storage
def cache_dir():
    path = os.path.join(BASE, "data", "cache")
    os.makedirs(path, exist_ok=True)
    return path

#8 Text Storage
def text_dir(topic):
    path = os.path.join(topic_dir(topic), "texts")
    os.makedirs(path, exist_ok=True)
    return path

#9 PDF Directory
def pdf_dir(topic):
    path = os.path.join(topic_dir(topic), "pdfs")
    os.makedirs(path, exist_ok=True)
    return path




