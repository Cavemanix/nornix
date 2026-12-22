"""Crash diagnostics for Nornix Android.

Python exceptions are copied to the public Downloads/Nornix folder on Android
10+ through MediaStore. A private faulthandler trace is also kept so a fatal
Python/native signal can be exported on the next launch.
"""
from __future__ import annotations

import faulthandler
import os
import platform as host_platform
import sys
import tempfile
import threading
import traceback
from datetime import datetime, timezone
from typing import Optional

APP_VERSION = "0.4.3"
_STAGE = "Diagnostikmodulen laddad"
_EVENTS: list[str] = []
_APP_DATA_DIR: Optional[str] = None
_FAULT_HANDLE = None
_ORIGINAL_EXCEPTHOOK = sys.excepthook
_ORIGINAL_THREADING_EXCEPTHOOK = getattr(threading, "excepthook", None)


def _timestamp() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def set_startup_stage(stage: str) -> None:
    """Record the last known startup stage without touching external storage."""
    global _STAGE
    _STAGE = str(stage or "Okänt uppstartssteg")
    _EVENTS.append(f"{_timestamp()} | {_STAGE}")
    del _EVENTS[:-40]


def configure_app_data_dir(path: str) -> None:
    global _APP_DATA_DIR
    if path:
        _APP_DATA_DIR = str(path)


def _private_dir() -> str:
    if _APP_DATA_DIR:
        return _APP_DATA_DIR
    android_private = os.environ.get("ANDROID_PRIVATE")
    if android_private and os.path.isdir(android_private):
        return android_private
    return tempfile.gettempdir()


def _android_device_info() -> str:
    if not (sys.platform == "android" or os.environ.get("ANDROID_ARGUMENT")):
        return f"Enhet: {host_platform.platform()}"
    try:
        from jnius import autoclass
        Build = autoclass("android.os.Build")
        Version = autoclass("android.os.Build$VERSION")
        return (
            f"Tillverkare: {Build.MANUFACTURER}\n"
            f"Modell: {Build.MODEL}\n"
            f"Android-version: {Version.RELEASE}\n"
            f"Android SDK: {Version.SDK_INT}"
        )
    except Exception as exc:
        return f"Android-information kunde inte läsas: {exc}"


def _write_downloads_mediastore(report: str) -> str:
    """Write a user-visible report using scoped storage (Android 10+)."""
    from jnius import autoclass

    BuildVersion = autoclass("android.os.Build$VERSION")
    if int(BuildVersion.SDK_INT) < 29:
        raise RuntimeError("MediaStore Downloads kräver Android 10 eller senare.")

    Activity = autoclass("org.kivy.android.PythonActivity")
    activity = Activity.mActivity
    if activity is None:
        raise RuntimeError("Android-aktiviteten är inte tillgänglig ännu.")

    Downloads = autoclass("android.provider.MediaStore$Downloads")
    ContentValues = autoclass("android.content.ContentValues")
    OutputStreamWriter = autoclass("java.io.OutputStreamWriter")

    now = datetime.now().astimezone().strftime("%Y%m%d_%H%M%S")
    filename = f"Nornix_crash_report_{now}.txt"
    values = ContentValues()
    values.put("_display_name", filename)
    values.put("mime_type", "text/plain")
    values.put("relative_path", "Download/Nornix")
    values.put("is_pending", 1)

    resolver = activity.getContentResolver()
    uri = resolver.insert(Downloads.EXTERNAL_CONTENT_URI, values)
    if uri is None:
        raise RuntimeError("Android kunde inte skapa rapportfilen i Hämtade filer.")

    writer = None
    try:
        stream = resolver.openOutputStream(uri)
        if stream is None:
            raise RuntimeError("Android kunde inte öppna rapportfilen för skrivning.")
        writer = OutputStreamWriter(stream, "UTF-8")
        writer.write(report)
        writer.flush()
        writer.close()
        writer = None

        ready = ContentValues()
        ready.put("is_pending", 0)
        resolver.update(uri, ready, None, None)
    except Exception:
        try:
            if writer is not None:
                writer.close()
            resolver.delete(uri, None, None)
        except Exception:
            pass
        raise

    return f"Hämtade filer/Nornix/{filename}"


def _write_legacy_downloads(report: str) -> str:
    """Best-effort fallback for Android 7–9 where scoped MediaStore is absent."""
    from jnius import autoclass

    BuildVersion = autoclass("android.os.Build$VERSION")
    if int(BuildVersion.SDK_INT) >= 29:
        raise RuntimeError("Den äldre lagringsvägen används bara före Android 10.")

    try:
        from android.permissions import Permission, check_permission, request_permissions
        permission = Permission.WRITE_EXTERNAL_STORAGE
        if not check_permission(permission):
            request_permissions([permission])
        if not check_permission(permission):
            raise PermissionError("Lagringsbehörighet saknas ännu.")
    except ImportError as exc:
        raise RuntimeError("Androids behörighetsmodul är inte tillgänglig.") from exc

    Environment = autoclass("android.os.Environment")
    downloads = str(Environment.getExternalStoragePublicDirectory(
        Environment.DIRECTORY_DOWNLOADS
    ).getAbsolutePath())
    folder = os.path.join(downloads, "Nornix")
    os.makedirs(folder, exist_ok=True)
    now = datetime.now().astimezone().strftime("%Y%m%d_%H%M%S")
    filename = f"Nornix_crash_report_{now}.txt"
    path = os.path.join(folder, filename)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(report)
    return path


def _publish_to_downloads(report: str) -> str:
    if not (sys.platform == "android" or os.environ.get("ANDROID_ARGUMENT")):
        raise RuntimeError("Offentlig Android-lagring finns bara på Android.")
    try:
        from jnius import autoclass
        BuildVersion = autoclass("android.os.Build$VERSION")
        if int(BuildVersion.SDK_INT) >= 29:
            return _write_downloads_mediastore(report)
        return _write_legacy_downloads(report)
    except Exception:
        raise


def _render_report(reason: str, app_version: str = APP_VERSION,
                   fatal_trace: str = "") -> str:
    lines = [
        "NORNIX – FELRAPPORT",
        "=" * 58,
        f"Tid: {_timestamp()}",
        f"Appversion: {app_version}",
        f"Python: {sys.version.replace(chr(10), ' ')}",
        f"Python-plattform: {sys.platform}",
        _android_device_info(),
        "",
        f"Senast kända uppstartssteg: {_STAGE}",
        "",
        "UPPSTARTSHISTORIK",
        "-" * 58,
    ]
    lines.extend(_EVENTS or ["Ingen uppstartshistorik registrerad."])
    lines.extend(["", "FEL / STACKTRACE", "-" * 58, reason or "Okänt fel."])
    if fatal_trace:
        lines.extend(["", "FATAL TRACE FRÅN FÖREGÅENDE KÖRNING", "-" * 58, fatal_trace])
    lines.extend([
        "",
        "Integritet: Rapporten innehåller teknisk information och stacktrace.",
        "Den innehåller inte sparade jobb, CV-text, sökningar eller kontouppgifter.",
        "",
    ])
    return "\n".join(lines)


def write_crash_report(reason: str, app_version: str = APP_VERSION,
                       fatal_trace: str = "") -> str:
    """Save an internal copy and try to export a readable copy to Downloads."""
    report = _render_report(reason, app_version, fatal_trace)
    internal_path = ""
    try:
        folder = _private_dir()
        os.makedirs(folder, exist_ok=True)
        internal_path = os.path.join(folder, "Nornix_crash_report.txt")
        with open(internal_path, "w", encoding="utf-8") as handle:
            handle.write(report)
    except Exception:
        internal_path = ""

    try:
        return _publish_to_downloads(report)
    except Exception as exc:
        if internal_path:
            try:
                with open(internal_path, "a", encoding="utf-8") as handle:
                    handle.write(f"\n\nExport till Hämtade filer misslyckades: {exc}\n")
            except Exception:
                pass
        return ""


def _handle_unhandled_exception(exc_type, exc_value, exc_tb) -> None:
    detail = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
    write_crash_report(detail)
    try:
        _ORIGINAL_EXCEPTHOOK(exc_type, exc_value, exc_tb)
    except Exception:
        pass


def _handle_thread_exception(args) -> None:
    detail = "".join(traceback.format_exception(
        args.exc_type, args.exc_value, args.exc_traceback
    ))
    write_crash_report("Okontrollerat fel i bakgrundstråd:\n" + detail)
    if _ORIGINAL_THREADING_EXCEPTHOOK:
        try:
            _ORIGINAL_THREADING_EXCEPTHOOK(args)
        except Exception:
            pass


def _install_faulthandler() -> None:
    """Keep a private fatal-signal trace that can be exported next time."""
    global _FAULT_HANDLE
    try:
        folder = _private_dir()
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, "Nornix_fatal_trace.txt")
        handle = open(path, "a+", encoding="utf-8")
        handle.seek(0)
        previous_trace = handle.read()
        if previous_trace.strip():
            # Export evidence left by a fatal signal in the previous process.
            report = _render_report(
                "Föregående process avslutades med en fatal signal eller interpreter-krasch.",
                fatal_trace=previous_trace,
            )
            try:
                _publish_to_downloads(report)
            except Exception:
                pass
        handle.seek(0)
        handle.truncate(0)
        handle.flush()
        faulthandler.enable(file=handle, all_threads=True)
        _FAULT_HANDLE = handle  # Keep it open for the lifetime of the process.
    except Exception:
        _FAULT_HANDLE = None


def install_exception_hooks(app_version: str = APP_VERSION) -> None:
    global APP_VERSION
    APP_VERSION = str(app_version)
    sys.excepthook = _handle_unhandled_exception
    if hasattr(threading, "excepthook"):
        threading.excepthook = _handle_thread_exception
    _install_faulthandler()


def initialize_diagnostics(app_version: str = APP_VERSION) -> None:
    install_exception_hooks(app_version)
    set_startup_stage("Python-starten har nått Nornix huvudmodul.")
