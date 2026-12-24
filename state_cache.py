"""Private JSON caches under .state/. Unreadable or malformed files start over empty."""
import json
import os


def load_state(path):
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_state(path, data):
    """Replace atomically. A failed write only costs the next build its cache."""
    temporary = path.with_suffix('.tmp')
    try:
        # ASCII escapes keep surrogate-escaped (non-UTF-8) filenames round-trippable.
        temporary.write_text(json.dumps(data), encoding='utf-8')
        temporary.chmod(0o600)
        os.replace(temporary, path)
    except OSError as error:
        print(f'Could not save {path.name} ({type(error).__name__})', flush=True)
