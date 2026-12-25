"""Private JSON caches under .state/. Unreadable or malformed files start over empty."""
import json
import os
from pathlib import Path
import tempfile


def load_state(path):
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_state(path, data):
    """Replace atomically. A failed write only costs the next build its cache."""
    temporary = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        # mkstemp creates the file 0600, under a name no concurrent build shares.
        fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=f'.{path.name}.', suffix='.tmp')
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            # ASCII escapes keep surrogate-escaped (non-UTF-8) filenames round-trippable.
            json.dump(data, handle)
        os.replace(temporary, path)
    except OSError as error:
        print(f'Could not save {path.name} ({type(error).__name__})', flush=True)
    finally:
        if temporary:
            Path(temporary).unlink(missing_ok=True)
