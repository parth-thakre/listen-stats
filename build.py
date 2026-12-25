#!/usr/bin/env python3
"""Build site/library.js from ListenBrainz (+ optional Last.fm & artwork) or synthetic demo data."""
import argparse
import collections
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
SITE = ROOT / "site"
STATE = ROOT / ".state"


def write_library(library, out_dir):
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / "library.js"
    out.write_text(
        "window.LIBRARY = " + json.dumps(library, ensure_ascii=False, separators=(",", ":")) + ";\n",
        encoding="utf-8",
    )
    return out


def _top_artist_rows(library, limit=80):
    counts = collections.Counter()
    for _, t, *_ in library["listens"]:
        counts.update(library["tracks"][t][2])
    rows = []
    for artist_index, _ in counts.most_common(limit):
        name, mbid, _area = library["artists"][artist_index]
        if mbid:
            rows.append({"name": name, "artist_mbid": mbid})
    return rows


def _collect_portraits(rows):
    """Commons portraits with their credits, then Spotify CDN portraits for artists without one."""
    portraits, credits = {}, []
    for row in rows:
        name = row["name"]
        if name in portraits:
            continue
        if row["portrait"]:
            portraits[name] = row["portrait"]
            attr = row["portrait_attribution"]
            credits.append({
                "name": name,
                "attribution": attr["artist"],
                "source": attr["source_url"],
                "license": attr["license"],
                "license_url": attr["license_url"],
            })
        elif "spotify_portrait" in row:
            portraits[name] = row["spotify_portrait"]["url"]
    return portraits, credits


def build_from_api(args):
    # Imported here so --demo runs without requests and Pillow installed.
    from cache_gallery_art import cache_library_art, is_trusted_cover_url
    from gen_library import build_library
    from itunes_artwork import enrich_library_itunes
    from lb_listens import fetch_raw_listens, make_session
    from lb_metadata import fetch_metadata, fetch_similar_users
    from prepare_listens import prepare

    STATE.mkdir(exist_ok=True, mode=0o700)
    out_dir = Path(args.out)
    session = make_session()
    try:
        raw = fetch_raw_listens(session, args.user)
        generated_at = datetime.now(timezone.utc).isoformat()

        extra = []
        if args.lastfm_user:
            from lastfm_listens import lastfm_extras
            try:
                extra, counts = lastfm_extras(session, raw, STATE / "lastfm-scrobbles.json", args.lastfm_user)
                print("Last.fm:", json.dumps(counts), flush=True)
            except Exception as err:
                print(f"Last.fm unavailable ({type(err).__name__}); using ListenBrainz only", flush=True)

        library_roots = [Path(p) for p in os.environ.get("LB_LIBRARY_ROOTS", "").split(os.pathsep) if p]
        if library_roots and not args.public:
            from local_artwork import enrich_listens
            for listens in (raw, extra):
                enrich_listens(listens, asset_dir=out_dir / "assets/library",
                               index_path=STATE / "library-art-index.json", roots=library_roots)

        metadata, mstats = fetch_metadata(session, [*raw, *extra], index_path=STATE / "recording-metadata.json")
        print("Recording metadata:", json.dumps(mstats), flush=True)

        listens = prepare(raw, metadata)
        if extra:
            added = prepare(extra, metadata)
            for item in added:
                item["_c"] = item["_c"] or item["_lastfm_cover"]
            listens = sorted(listens + added, key=lambda l: l["listened_at"])

        library = build_library(listens, generated_at)
        library["user"] = args.user
        library["standalone"] = True
        library["tz_name"] = args.tz
        library["tz_offset"] = int(datetime.now(ZoneInfo(args.tz)).utcoffset().total_seconds())
        library["portraits"] = {}
        library["portrait_credits"] = []
        library["similar_users"] = [] if args.public else fetch_similar_users(session, args.user)

        if args.public:
            # Without --covers, publish no artwork; with it, keep only verified HTTPS cover URLs.
            for rows, cover in ((library["albums"], 2), (library["tracks"], 3)):
                for row in rows:
                    if row[cover] and not (args.covers and is_trusted_cover_url(row[cover])):
                        row[cover] = None
        elif args.cache_covers:
            cstats = cache_library_art(
                library, public=out_dir, failure_path=STATE / "cover-failures.json", max_downloads=60
            )
            print("Cover cache:", json.dumps(cstats), flush=True)

        if args.covers:
            remote_only = args.public or not args.cache_covers
            istats = enrich_library_itunes(
                library, public=out_dir, index_path=STATE / "itunes-art.json",
                max_lookups=args.itunes_lookups, remote_only=remote_only,
            )
            print("iTunes artwork (remote):" if args.public else "iTunes artwork:", json.dumps(istats), flush=True)

        if args.portraits:
            from artist_portraits import enrich_portraits
            from spotify_portraits import enrich_spotify_portraits
            rows = _top_artist_rows(library)
            pstats = enrich_portraits(
                rows, public=out_dir, index_path=STATE / "artist-portraits.json",
                seconds=60, max_artists=args.portrait_lookups,
            )
            sstats = enrich_spotify_portraits(
                rows, index_path=STATE / "spotify-portraits.json",
                seconds=60, max_artists=args.portrait_lookups,
            )
            library["portraits"], library["portrait_credits"] = _collect_portraits(rows)
            print("Artist portraits (Commons):", json.dumps(pstats), flush=True)
            print("Artist portraits (Spotify):", json.dumps(sstats),
                  f"total_published={len(library['portraits'])}", flush=True)

        out = write_library(library, out_dir)
        al_cov = sum(1 for a in library["albums"] if a[2])
        tr_cov = sum(1 for t in library["tracks"] if t[3])
        print(
            f"Published {len(library['listens']):,} listens -> {out} "
            f"(covers: {tr_cov}/{len(library['tracks'])} tracks, {al_cov}/{len(library['albums'])} albums; "
            f"portraits: {len(library['portraits'])})",
            flush=True,
        )
    finally:
        session.close()


def main():
    parser = argparse.ArgumentParser(description="Build static listening-stats snapshot.")
    parser.add_argument("--demo", action="store_true", help="Build synthetic initials-only demo data.")
    parser.add_argument("--user", default=os.environ.get("LB_USER", ""), help="ListenBrainz username.")
    parser.add_argument("--lastfm-user", default=os.environ.get("LASTFM_USER", ""), help="Optional Last.fm username.")
    parser.add_argument("--tz", default=os.environ.get("LB_TZ", "UTC"), help="IANA timezone name (default: UTC).")
    parser.add_argument("--public", action="store_true", help="Public-safe build: no similar users or local paths.")
    parser.add_argument("--covers", action="store_true", help="Include remote album/track covers (CAA, Last.fm, iTunes).")
    parser.add_argument("--portraits", action="store_true",
                        help="Fetch artist portraits (openly licensed Wikimedia Commons photos, else Spotify CDN URLs).")
    parser.add_argument("--itunes-lookups", type=int, default=60, help="Max new iTunes lookups per run (default: 60).")
    parser.add_argument("--portrait-lookups", type=int, default=40, help="Max new portrait lookups per run (default: 40).")
    parser.add_argument("--cache-covers", action="store_true", help="Self-hosted mode: cache covers locally as WebP.")
    parser.add_argument("--out", default=str(SITE), help="Output directory (default: site/).")
    args = parser.parse_args()

    if args.demo:
        from demo_data import build_demo_library
        lib = build_demo_library()
        out = write_library(lib, Path(args.out))
        print(f"Wrote synthetic demo ({len(lib['listens'])} listens) -> {out}")
        return
    if not args.user:
        parser.error("Provide --user <listenbrainz_username> (or pass --demo for synthetic data).")
    build_from_api(args)


if __name__ == "__main__":
    main()
