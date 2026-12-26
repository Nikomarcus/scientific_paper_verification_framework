import os
import tarfile
import shutil
from utils.paths import source_dir, extracted_dir
from logger import get_logger

logger = get_logger()

async def download_source(session, url, pid, topic, limiter):
    await limiter.acquire()

    folder = source_dir(topic)
    os.makedirs(folder, exist_ok=True)

    async with session.get(url, timeout=60) as response:

        if response.status != 200:
            body = await response.text()
            raise Exception(f"{response.status} {url}\n{body}")
        data = await response.read()

        if data[:2] == b"\x1f\x8b":
            ext = ".tar.gz"
        elif data[:4] == b"%PDF":
            ext = ".pdf"
        else:
            raise ValueError(f"Unknown file type for {pid}")

        path = os.path.join(folder, pid + ext)

        if os.path.exists(path):
            logger.info(f"Cache hit {pid}")
            return path

        with open(path, "wb") as f:
            f.write(data)
        return path


def extract_source(archive_path, pid, topic):

    output_dir = os.path.join(extracted_dir(topic), pid)

    os.makedirs(output_dir, exist_ok=True)
    
    if os.listdir(output_dir):
        return output_dir

    if archive_path.endswith(".pdf"):
        shutil.copy2(archive_path, os.path.join(output_dir, f"{pid}.pdf"))
        return output_dir
    
    try:
        with tarfile.open(archive_path, "r:*") as tar:
            tar.extractall(output_dir)
            return output_dir
    except Exception as e:
        logger.warning(f"{pid}: extraction failed {e}")
        return ""


