"""Cache release-art URLs locally as WebP thumbnails so browsers never hit flaky remote hosts."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
import os
import re
import time
from urllib.parse import urlsplit

import requests
from PIL import Image

from state_cache import load_state, save_state

ALLOWED_HOSTS = {
    "archive.org",
    "coverartarchive.org",
    "lastfm.freetls.fastly.net",
    "lastfm-img.freetls.fastly.net",
}
MZSTATIC_RE = re.compile(r"^is\d+-ssl\.mzstatic\.com$", re.I)
FAILURE_TTL = 86400


def is_trusted_cover_url(url):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname:
        return False
    host = parsed.hostname.lower()
    return host in ALLOWED_HOSTS or bool(MZSTATIC_RE.match(host))


def cached_path(url, public):
    return public / "assets" / "covers" / (sha256(url.encode()).hexdigest()[:24] + ".webp")


def download_cover(url, public):
    """Save url as a WebP thumbnail unless already cached; return its path relative to public."""
    target = cached_path(url, public)
    if not target.is_file():
        with requests.get(url, timeout=(8, 20), stream=True,
                          headers={"User-Agent": "listen-stats/1.0"}) as response:
            response.raise_for_status()
            content = bytearray()
            for chunk in response.iter_content(65536):
                content.extend(chunk)
                if len(content) > 5_000_000:
                    raise ValueError("Cover larger than 5 MB")
        with Image.open(BytesIO(content)) as image:
            image.thumbnail((512, 512))
            temporary = target.with_suffix(".tmp")
            image.convert("RGB").save(temporary, "WEBP", quality=88)
            os.replace(temporary, target)
    return str(target.relative_to(public))


def cache_library_art(library, *, public, failure_path, max_downloads):
    """Cache remote cover URLs referenced by LIBRARY albums and tracks into assets/covers/.

    Returns stats dict. Failed downloads are cleared to None so iTunes fallback or
    the client's empty-state monogram handles them cleanly instead of timing out in-browser.
    """
    (public / "assets" / "covers").mkdir(parents=True, exist_ok=True)
    now = time.time()
    failures = load_state(failure_path)
    covers = [a[2] for a in library["albums"]] + [t[3] for t in library["tracks"]]
    urls = [u for u in dict.fromkeys(covers) if u]
    mapping = {}
    to_fetch = []
    for u in urls:
        if u.startswith("assets/"):
            mapping[u] = u
        elif cached_path(u, public).is_file():
            mapping[u] = str(cached_path(u, public).relative_to(public))
            failures.pop(u, None)
        elif not is_trusted_cover_url(u) or now - failures.get(u, 0) < FAILURE_TTL:
            mapping[u] = None
        else:
            to_fetch.append(u)

    batch = to_fetch[:max_downloads]

    def worker(url):
        try:
            return url, download_cover(url, public)
        except (requests.RequestException, OSError, ValueError) as error:
            print(f"Cover unavailable ({type(error).__name__}): {url}", flush=True)
            return url, None

    fetched_ok = 0
    with ThreadPoolExecutor(max_workers=6) as pool:
        for url, resolved in pool.map(worker, batch):
            mapping[url] = resolved
            if resolved:
                fetched_ok += 1
                failures.pop(url, None)
            else:
                failures[url] = now

    save_state(failure_path, {u: ts for u, ts in failures.items() if now - ts < FAILURE_TTL * 7})

    # Covers past this run's download budget keep their remote URL.
    for album in library["albums"]:
        album[2] = mapping.get(album[2], album[2])
    for track in library["tracks"]:
        track[3] = mapping.get(track[3], track[3])

    return {
        "total_urls": len(urls),
        "cached_local": sum(1 for v in mapping.values() if v),
        "fetched_ok": fetched_ok,
        "fetched_fail": len(batch) - fetched_ok,
        "deferred": len(to_fetch) - len(batch),
    }
