"""Fetch a user's full raw listen history from ListenBrainz."""
import json
import time
from collections import Counter

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from lb_metadata import API_ROOT


def make_session():
    session = requests.Session()
    retry = Retry(
        total=6,
        backoff_factor=1,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",),
    )
    session.mount("https://", HTTPAdapter(max_retries=retry))
    session.headers["User-Agent"] = "listen-stats/1.0"
    return session


def fetch_raw_listens(session, username):
    listens = []
    max_ts = None
    seen = Counter()

    while True:
        params = {"count": 1000}
        if max_ts is not None:
            params["max_ts"] = max_ts
        response = session.get(f"{API_ROOT}/user/{username}/listens", params=params, timeout=60)
        response.raise_for_status()
        page = response.json()["payload"].get("listens", [])
        if not page:
            break

        page_seen = Counter()
        for listen in page:
            # Preserve identical records within a page, but don't count the
            # overlapping boundary page twice. A multiset matters for imports
            # that contain two identical listens in the same second.
            metadata = listen.get("track_metadata") or {}
            key = (listen.get("inserted_at"), int(listen["listened_at"]),
                   listen.get("recording_msid"),
                   json.dumps(metadata, sort_keys=True, ensure_ascii=False))
            page_seen[key] += 1
            if page_seen[key] > seen[key]:
                listens.append(listen)
        seen |= page_seen

        oldest = min(int(item["listened_at"]) for item in page)
        print(f"Raw listens: {len(listens)}", flush=True)
        if len(page) < 1000:
            break
        # max_ts is exclusive: include the oldest second again, so ties split
        # across pages survive. Fail closed if a whole page shares one second.
        next_max = oldest + 1
        if max_ts is not None and next_max >= max_ts:
            raise RuntimeError("Pagination made no progress; snapshot not replaced")
        max_ts = next_max
        time.sleep(0.2)

    return listens
