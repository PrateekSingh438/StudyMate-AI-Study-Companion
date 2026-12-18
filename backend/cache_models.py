"""Image build only. Use matching local artifacts or exact revision downloads."""
import hashlib
import os
from pathlib import Path
import shutil

import requests
import tiktoken

for line in Path("model-sha256.txt").read_text().splitlines():
    digest, relative = line.split()
    target = Path(os.environ["HF_HUB_CACHE"]) / relative
    target.parent.mkdir(exist_ok=True, parents=True)
    cached = Path("/context/model-cache") / relative
    if cached.is_file():
        shutil.copyfile(cached, target)
    else:
        model, _, revision, name = relative.split("/", 3)
        repo = model.removeprefix("models--").replace("--", "/")
        with requests.get(f"https://huggingface.co/{repo}/resolve/{revision}/{name}",
                          stream=True, timeout=120) as response:
            response.raise_for_status()
            with target.open("wb") as output:
                for block in response.iter_content(1024 * 1024):
                    output.write(block)
    with target.open("rb") as content:
        if hashlib.file_digest(content, "sha256").hexdigest() != digest:
            raise RuntimeError("Unexpected model digest")

tiktoken.get_encoding("o200k_base")
