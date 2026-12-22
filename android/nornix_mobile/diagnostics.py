"""Crash diagnostics for Nornix Android.

Python exceptions are exported to Downloads/Nornix through MediaStore.
A private fatal-signal trace and startup breadcrumbs are recovered on the
next launch if Android terminates the process before Python can report.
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

APP_VERSION = "0.5.0"
_STAGE = "Diagnostikmodulen laddad"
_EVENTS: list[str] = []
_APP_DATA_DIR: Optional[str] = None
_DIAGNOSTICS_DIR: Optional[str] = None
_FAULT_HANDLE = None
_ORIGINAL_EXCEPTHOOK = sys.excepthook
_ORIGINAL_THREADING_EXCEPTHOOK = getattr(threading, "excepthook", None)


def _timestamp() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _private_dir() -> str:
    global _DIAGNOSTICS_DIR
    if _DIAGNOSTICS_DIR:
        return _DIAGNOSTICS_DIR
    android_private = os.environ.get("ANDROID_PRIVATE")
    if android_private and os.path.isdir(android_private):
        _DIAGNOSTICS_DIR = android_private
    else:
        _DIAGNOSTICS_DIR = tempfile.gettempdir()
    return _DIAGNOSTICS_DIR


def _write_session_state(status: str) -> None:
    try:
        folder = _private_dir()
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "Nornix_session_state.txt"), "w", encoding="utf-8") as handle:
            handle.write(status)
    except Exception:
        pass


def set_startup_stage(stage: str) -> None:
    """Record and persist the last known startup stage."""
    global _STAGE
    _STAGE = str(stage or "Okänt uppstartssteg")
    event = f"{_timestamp()} | {_STAGE}"
    _EVENTS.append(event)
    del _EVENTS[:-40]
    try:
        folder = _private_dir()
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "Nornix_startup_trace.txt"), "a", encoding="utf-8") as handle:
            handle.write(event + "\n")
    except Exception:
        pass


def configure_app_data_dir(path: str) -> None:
    global _APP_DATA_DIR
    if path:
        _APP_DATA_DIR = str(path)


def _android_device_info() -> str:
    if not (sys.platform == "android" or os.environ.get("ANDROID_ARGUMENT") or os.environ.get("ANDROID_PRIVATE")):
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
    """Best-effort fallback for Android 7–9."""
    from jnius import autoclass
    from android.permissions import Permission, check_permission, request_permissions

    permission = Permission.WRITE_EXTERNAL_STORAGE
    if not check_permission(permission):
        request_permissions([permission])
    if not check_permission(permission):
        raise PermissionError("Behörighet till delad lagring saknas ännu.")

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
    from jnius import autoclass
    BuildVersion = autoclass("android.os.Build$VERSION")
    if int(BuildVersion.SDK_INT) >= 29:
        return _write_downloads_mediastore(report)
    return _write_legacy_downloads(report)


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


def _export_previous_unclean_session() -> None:
    folder = _private_dir()
    state_path = os.path.join(folder, "Nornix_session_state.txt")
    trace_path = os.path.join(folder, "Nornix_fatal_trace.txt")
    startup_path = os.path.join(folder, "Nornix_startup_trace.txt")
    try:
        with open(state_path, encoding="utf-8") as handle:
            previous_state = handle.read().strip()
    except Exception:
        previous_state = ""
    try:
        with open(trace_path, encoding="utf-8") as handle:
            fatal_trace = handle.read()
    except Exception:
        fatal_trace = ""
    try:
        with open(startup_path, encoding="utf-8") as handle:
            previous_startup = handle.read()
    except Exception:
        previous_startup = ""

    if previous_state in {"RUNNING", "REPORT_PENDING"} or fatal_trace.strip():
        if previous_startup.strip():
            last_event = previous_startup.strip().splitlines()[-1]
            if " | " in last_event:
                global _STAGE
                _STAGE = last_event.split(" | ", 1)[1]
        reason = (
            "Föregående körning avslutades utan att appen hann markera normal stängning. "
            "Det kan bero på en krasch, tvångsavslut eller att Android avslutade processen. "
            "Rapporten visar den senast sparade uppstartsfasen."
        )
        report = _render_report(reason, fatal_trace=fatal_trace)
        report += "\n\nUPPSTARTSHISTORIK FRÅN FÖREGÅENDE KÖRNING\n" + (
            previous_startup or "Ingen sparad uppstartshistorik."
        )
        try:
            os.makedirs(folder, exist_ok=True)
            with open(os.path.join(folder, "Nornix_previous_crash_report.txt"), "w", encoding="utf-8") as handle:
                handle.write(report)
        except Exception:
            pass
        try:
            _publish_to_downloads(report)
        except Exception:
            pass

    for path in (trace_path, startup_path):
        try:
            with open(path, "w", encoding="utf-8"):
                pass
        except Exception:
            pass


def write_crash_report(reason: str, app_version: str = APP_VERSION,
                       fatal_trace: str = "") -> str:
    """Save an internal copy and try to export a readable copy to Downloads."""
    report = _render_report(reason, app_version, fatal_trace)
    internal_paths = []
    for folder in dict.fromkeys(filter(None, (_private_dir(), _APP_DATA_DIR))):
        try:
            os.makedirs(folder, exist_ok=True)
            internal_path = os.path.join(folder, "Nornix_crash_report.txt")
            with open(internal_path, "w", encoding="utf-8") as handle:
                handle.write(report)
            internal_paths.append(internal_path)
        except Exception:
            pass

    try:
        export_path = _publish_to_downloads(report)
        _write_session_state("CRASH_REPORTED")
        return export_path
    except Exception as exc:
        for internal_path in internal_paths:
            try:
                with open(internal_path, "a", encoding="utf-8") as handle:
                    handle.write(f"\n\nExport till Hämtade filer misslyckades: {exc}\n")
            except Exception:
                pass
        _write_session_state("REPORT_PENDING")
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
    """Keep a private fatal-signal trace that can be exported on next launch."""
    global _FAULT_HANDLE
    try:
        folder = _private_dir()
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, "Nornix_fatal_trace.txt")
        handle = open(path, "a+", encoding="utf-8")
        handle.seek(0)
        handle.truncate(0)
        handle.flush()
        faulthandler.enable(file=handle, all_threads=True)
        _FAULT_HANDLE = handle
    except Exception:
        _FAULT_HANDLE = None


def install_exception_hooks(app_version: str = APP_VERSION) -> None:
    global APP_VERSION
    APP_VERSION = str(app_version)
    sys.excepthook = _handle_unhandled_exception
    if hasattr(threading, "excepthook"):
        threading.excepthook = _handle_thread_exception
    _install_faulthandler()


def mark_clean_shutdown() -> None:
    """Mark the previous process as having exited through Kivy's normal hook."""
    _write_session_state("CLEAN")


def initialize_diagnostics(app_version: str = APP_VERSION) -> None:
    _export_previous_unclean_session()
    _write_session_state("RUNNING")
    install_exception_hooks(app_version)
    set_startup_stage("Python-starten har nått Nornix huvudmodul.")
