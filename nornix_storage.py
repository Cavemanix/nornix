"""Atomic JSON persistence helpers used by Nornix."""
import datetime as dt
import json
import os
import tempfile
import threading

_JSON_LOCKS = {}
_JSON_LOCKS_GUARD = threading.Lock()
_ERROR_HANDLER = None


def set_error_handler(handler):
    """Register the application's logger without coupling this module to the GUI."""
    global _ERROR_HANDLER
    _ERROR_HANDLER = handler


def _log(context, exc):
    try:
        if _ERROR_HANDLER:
            _ERROR_HANDLER(context, exc)
    except Exception:
        pass


def _json_lock(path):
    key = os.path.abspath(path)
    with _JSON_LOCKS_GUARD:
        return _JSON_LOCKS.setdefault(key, threading.RLock())


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except FileNotFoundError:
        return default
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        # Preserve malformed data for recovery instead of silently overwriting it.
        try:
            stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
            os.replace(path, f"{path}.corrupt-{stamp}")
        except OSError:
            pass
        _log(f"Ogiltig JSON i {os.path.basename(path)} (filen har bevarats om möjligt)", exc)
        return default
    except OSError as exc:
        _log(f"Kunde inte läsa {os.path.basename(path)}", exc)
        return default


def save_json(path, obj, indent=1):
    """Write atomically with a unique temporary file; return False on failure."""
    temp_path = None
    try:
        data = json.dumps(obj, ensure_ascii=False, indent=indent)
        folder = os.path.dirname(os.path.abspath(path))
        os.makedirs(folder, exist_ok=True)
        with _json_lock(path):
            fd, temp_path = tempfile.mkstemp(
                prefix=os.path.basename(path) + ".", suffix=".tmp", dir=folder
            )
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_path, path)
            temp_path = None
        return True
    except Exception as exc:
        if temp_path:
            try:
                os.unlink(temp_path)
            except OSError:
                pass
        _log(f"Kunde inte spara {os.path.basename(path)}", exc)
        return False
