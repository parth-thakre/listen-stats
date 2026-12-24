"""Annotate raw listens with the cover, duration and metadata fields build_library uses."""
from local_artwork import trusted_local_cover

COUNTRY_OF = {
    'Mumbai': 'India', 'Maharashtra': 'India', 'New Delhi': 'India', 'Delhi': 'India', 'Kolkata': 'India',
    'Calcutta': 'India', 'Chennai': 'India', 'Madras': 'India', 'Bengaluru': 'India', 'Bangalore': 'India',
    'Hyderabad': 'India', 'Pune': 'India', 'West Bengal': 'India', 'Tamil Nadu': 'India', 'Karnataka': 'India',
    'Kerala': 'India', 'Punjab': 'India', 'Gujarat': 'India', 'Uttar Pradesh': 'India', 'Bihar': 'India',
    'Andhra Pradesh': 'India', 'Telangana': 'India', 'Rajasthan': 'India', 'Goa': 'India', 'Jaipur': 'India',
    'Lucknow': 'India', 'Ahmedabad': 'India', 'Amritsar': 'India', 'Chandigarh': 'India', 'Patna': 'India',
    'Lahore': 'Pakistan', 'Karachi': 'Pakistan', 'Islamabad': 'Pakistan', 'Faisalabad': 'Pakistan',
    'Dhaka': 'Bangladesh', 'Kathmandu': 'Nepal', 'Colombo': 'Sri Lanka',
    'London': 'United Kingdom', 'England': 'United Kingdom', 'Scotland': 'United Kingdom', 'Wales': 'United Kingdom',
    'Northern Ireland': 'United Kingdom', 'Manchester': 'United Kingdom', 'Liverpool': 'United Kingdom',
    'Birmingham': 'United Kingdom', 'Glasgow': 'United Kingdom', 'Dublin': 'Ireland',
    'New York': 'United States', 'Los Angeles': 'United States', 'California': 'United States', 'Texas': 'United States',
    'Florida': 'United States', 'Georgia': 'United States', 'Illinois': 'United States', 'Chicago': 'United States',
    'Nashville': 'United States', 'Tennessee': 'United States', 'Atlanta': 'United States', 'Washington': 'United States',
    'Michigan': 'United States', 'Detroit': 'United States', 'Pennsylvania': 'United States', 'Philadelphia': 'United States',
    'New Jersey': 'United States', 'Massachusetts': 'United States', 'Boston': 'United States', 'Ohio': 'United States',
    'Minnesota': 'United States', 'Seattle': 'United States', 'Miami': 'United States', 'Houston': 'United States',
    'Brooklyn': 'United States', 'Manhattan': 'United States', 'Hawaii': 'United States', 'Arizona': 'United States',
    'Colorado': 'United States', 'Oregon': 'United States', 'Nevada': 'United States', 'Las Vegas': 'United States',
    'Seoul': 'South Korea', 'Busan': 'South Korea', 'Tokyo': 'Japan', 'Osaka': 'Japan', 'Toronto': 'Canada',
    'Ontario': 'Canada', 'Quebec': 'Canada', 'Vancouver': 'Canada', 'Montreal': 'Canada', 'Stockholm': 'Sweden',
    'Sydney': 'Australia', 'Melbourne': 'Australia', 'Auckland': 'New Zealand', 'Berlin': 'Germany', 'Paris': 'France',
    'Amsterdam': 'Netherlands', 'Oslo': 'Norway', 'Copenhagen': 'Denmark', 'Madrid': 'Spain', 'Barcelona': 'Spain',
    'Rome': 'Italy', 'Milan': 'Italy', 'Lisbon': 'Portugal', 'Kingston': 'Jamaica', 'Lagos': 'Nigeria',
    'Mexico City': 'Mexico', 'Buenos Aires': 'Argentina', 'São Paulo': 'Brazil', 'Rio de Janeiro': 'Brazil',
    'Jammu and Kashmir': 'India', 'Reims': 'France', 'Cambridge': 'United Kingdom', 'Bristol': 'United Kingdom',
    'Olympia': 'United States', 'Sacramento': 'United States', 'Dallas': 'United States', 'Oxford': 'United Kingdom',
}


def country(area):
    return COUNTRY_OF.get(area, area)


def caa(mbid, caa_id):
    if mbid and caa_id:
        return f'https://archive.org/download/mbid-{mbid}/mbid-{mbid}-{caa_id}_thumb250.jpg'
    return None


def cover_of(listen, meta):
    local = trusted_local_cover(listen)
    if local:
        return local
    mapping = listen['track_metadata'].get('mbid_mapping') or {}
    remote = caa(mapping.get('caa_release_mbid'), mapping.get('caa_id'))
    if remote:
        return remote
    release = (meta or {}).get('release') or {}
    return caa(release.get('caa_release_mbid'), release.get('caa_id'))


def minutes(listen, meta):
    info = listen['track_metadata'].get('additional_info') or {}
    if info.get('duration_ms'):
        return info['duration_ms'] / 60000
    if info.get('duration'):
        return info['duration'] / 60
    if (meta or {}).get('length'):
        return meta['length'] / 60000
    return 3.9


def release_year(meta, latest):
    """The recording's first release year, else the release year; None if implausible."""
    meta = meta or {}
    year = str(meta.get('first_release_date') or '')[:4]
    if not year.isdigit():
        year = str((meta.get('release') or {}).get('year') or '')[:4]
    return int(year) if year.isdigit() and 1900 <= int(year) <= latest else None


def genre_tags(meta):
    """Recording tags first, then release group, then artist tags; at most three."""
    g = (meta or {}).get('genres') or {}
    return [t for t, _ in (g.get('recording') or g.get('release_group') or g.get('artist') or [])[:3]]


def prepare(raw_listens, metadata):
    """Listens sorted oldest first and annotated in place."""
    listens = sorted(raw_listens, key=lambda x: x['listened_at'])
    if not listens:
        raise ValueError('No listens')
    for l in listens:
        tm = l['track_metadata']
        mapping, info = tm.get('mbid_mapping') or {}, tm.get('additional_info') or {}
        meta = metadata.get((mapping.get('recording_mbid') or '').lower())
        l['_meta'] = meta
        l['_tr'] = tm.get('track_name', '?')
        l['_c'] = cover_of(l, meta)
        l['_m'] = minutes(l, meta)
        l['_len'] = (meta or {}).get('length') or info.get('duration_ms') or (
            int(info['duration'] * 1000) if info.get('duration') else None
        )
    return listens
