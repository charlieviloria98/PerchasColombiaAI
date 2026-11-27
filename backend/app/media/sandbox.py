"""Aislamiento de subprocesos con Windows Job Objects (P-01, P-02).

Cada subproceso (trabajador de imágenes, FFmpeg, FFprobe) se crea SUSPENDIDO, se asigna a un
Job Object propio y solo entonces se reanuda: no ejecuta ni una instrucción fuera del Job.

Límites del Job:

* ``JOB_OBJECT_LIMIT_PROCESS_MEMORY``: memoria comprometida máxima por proceso (1 GB para
  Pillow, 2 GB para FFmpeg). Al superarla las reservas fallan y el proceso termina con error.
* ``JOB_OBJECT_LIMIT_ACTIVE_PROCESS = 1``: no puede lanzar otros procesos.
* ``JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE``: si el backend cierra el handle (o muere), Windows mata
  todo lo que siga en el Job; no quedan huérfanos.
* ``JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION``: un fallo no abre el diálogo de errores.
* Prioridad BELOW_NORMAL y restricciones de interfaz (portapapeles, escritorio, átomos...).
* Tiempo máximo de reloj: al vencer, ``TerminateJobObject`` mata el Job entero.

Además: ``CREATE_NO_WINDOW``, ``stdin`` cerrado, sin shell, entorno mínimo y solo los handles
de stdout/stderr heredados (``close_fds=True`` usa la lista explícita de handles).

Fuera de Windows (solo desarrollo) no hay Job Object: se ejecuta con timeout simple.
"""

from __future__ import annotations

import contextlib
import ctypes
import os
import subprocess
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from app.media.errors import MediaTimeoutError, MediaToolError

IS_WINDOWS: Final[bool] = sys.platform == "win32"

CREATE_SUSPENDED: Final[int] = 0x00000004
CREATE_NO_WINDOW: Final[int] = 0x08000000
BELOW_NORMAL_PRIORITY_CLASS: Final[int] = 0x00004000

JOB_OBJECT_LIMIT_ACTIVE_PROCESS: Final[int] = 0x00000008
JOB_OBJECT_LIMIT_PRIORITY_CLASS: Final[int] = 0x00000020
JOB_OBJECT_LIMIT_PROCESS_MEMORY: Final[int] = 0x00000100
JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION: Final[int] = 0x00000400
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE: Final[int] = 0x00002000
#: Portapapeles, escritorio, átomos globales, parámetros del sistema, cierre de sesión...
JOB_OBJECT_UILIMIT_ALL: Final[int] = 0x000000FF

JOB_LIMIT_FLAGS: Final[int] = (
    JOB_OBJECT_LIMIT_ACTIVE_PROCESS
    | JOB_OBJECT_LIMIT_PRIORITY_CLASS
    | JOB_OBJECT_LIMIT_PROCESS_MEMORY
    | JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION
    | JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
)

_JOB_BASIC_UI_RESTRICTIONS = 4
_JOB_EXTENDED_LIMIT_INFORMATION = 9
_PROCESS_SET_QUOTA = 0x0100
_PROCESS_TERMINATE = 0x0001
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_THREAD_SUSPEND_RESUME = 0x0002
_TH32CS_SNAPTHREAD = 0x00000004
_INVALID_HANDLE = ctypes.c_void_p(-1).value
_MAX_CAPTURE = 4 * 1024 * 1024


@dataclass(frozen=True)
class ProcessResult:
    """Resultado de un subproceso."""

    returncode: int
    stdout: bytes
    stderr: bytes
    #: Pico de memoria comprometida de un proceso del Job (``None`` fuera de Windows).
    peak_memory_bytes: int | None = None


class _BasicLimit(ctypes.Structure):
    _fields_ = (
        ("PerProcessUserTimeLimit", ctypes.c_int64),
        ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", ctypes.c_uint32),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", ctypes.c_uint32),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", ctypes.c_uint32),
        ("SchedulingClass", ctypes.c_uint32),
    )


class _IoCounters(ctypes.Structure):
    _fields_ = tuple(
        (name, ctypes.c_uint64)
        for name in (
            "ReadOperationCount",
            "WriteOperationCount",
            "OtherOperationCount",
            "ReadTransferCount",
            "WriteTransferCount",
            "OtherTransferCount",
        )
    )


class ExtendedLimit(ctypes.Structure):
    """``JOBOBJECT_EXTENDED_LIMIT_INFORMATION``."""

    _fields_ = (
        ("BasicLimitInformation", _BasicLimit),
        ("IoInfo", _IoCounters),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    )


class _ThreadEntry(ctypes.Structure):
    _fields_ = (
        ("dwSize", ctypes.c_uint32),
        ("cntUsage", ctypes.c_uint32),
        ("th32ThreadID", ctypes.c_uint32),
        ("th32OwnerProcessID", ctypes.c_uint32),
        ("tpBasePri", ctypes.c_int32),
        ("tpDeltaPri", ctypes.c_int32),
        ("dwFlags", ctypes.c_uint32),
    )


def _kernel32() -> Any:
    """kernel32 con firmas explícitas (los HANDLE son punteros de 64 bits)."""
    if sys.platform != "win32":  # pragma: no cover - solo Windows
        raise MediaToolError("Los Job Objects solo existen en Windows.")
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    handle, boolean, dword = ctypes.c_void_p, ctypes.c_int, ctypes.c_uint32
    signatures: dict[str, tuple[list[Any], Any]] = {
        "CreateJobObjectW": ([ctypes.c_void_p, ctypes.c_wchar_p], handle),
        "SetInformationJobObject": ([handle, ctypes.c_int, ctypes.c_void_p, dword], boolean),
        "QueryInformationJobObject": (
            [handle, ctypes.c_int, ctypes.c_void_p, dword, ctypes.POINTER(dword)],
            boolean,
        ),
        "AssignProcessToJobObject": ([handle, handle], boolean),
        "TerminateJobObject": ([handle, ctypes.c_uint], boolean),
        "CloseHandle": ([handle], boolean),
        "OpenProcess": ([dword, boolean, dword], handle),
        "OpenThread": ([dword, boolean, dword], handle),
        "ResumeThread": ([handle], dword),
        "CreateToolhelp32Snapshot": ([dword, dword], handle),
        "Thread32First": ([handle, ctypes.POINTER(_ThreadEntry)], boolean),
        "Thread32Next": ([handle, ctypes.POINTER(_ThreadEntry)], boolean),
        "IsProcessInJob": ([handle, handle, ctypes.POINTER(boolean)], boolean),
    }
    for name, (argtypes, restype) in signatures.items():
        func = getattr(k32, name)
        func.argtypes = argtypes
        func.restype = restype
    return k32


def _win_error(what: str) -> MediaToolError:
    code = ctypes.get_last_error() if IS_WINDOWS else 0
    return MediaToolError(f"No se pudo aislar el subproceso ({what}, error {code}).")


def job_limits(memory_limit_bytes: int) -> ExtendedLimit:
    """Estructura de límites que se aplica a cada Job."""
    info = ExtendedLimit()
    info.BasicLimitInformation.LimitFlags = JOB_LIMIT_FLAGS
    info.BasicLimitInformation.ActiveProcessLimit = 1
    info.BasicLimitInformation.PriorityClass = BELOW_NORMAL_PRIORITY_CLASS
    info.ProcessMemoryLimit = memory_limit_bytes
    return info


def _create_job(k32: Any, memory_limit_bytes: int) -> Any:
    job = k32.CreateJobObjectW(None, None)
    if not job:
        raise _win_error("CreateJobObject")
    info = job_limits(memory_limit_bytes)
    ui = ctypes.c_uint32(JOB_OBJECT_UILIMIT_ALL)
    ok = k32.SetInformationJobObject(
        job, _JOB_EXTENDED_LIMIT_INFORMATION, ctypes.byref(info), ctypes.sizeof(info)
    ) and k32.SetInformationJobObject(
        job, _JOB_BASIC_UI_RESTRICTIONS, ctypes.byref(ui), ctypes.sizeof(ui)
    )
    if not ok:
        error = _win_error("SetInformationJobObject")
        k32.CloseHandle(job)
        raise error
    return job


def _resume_all_threads(k32: Any, pid: int) -> int:
    """Reanuda los hilos del proceso creado con ``CREATE_SUSPENDED`` (Toolhelp32)."""
    snap = k32.CreateToolhelp32Snapshot(_TH32CS_SNAPTHREAD, 0)
    if not snap or snap == _INVALID_HANDLE:
        raise _win_error("CreateToolhelp32Snapshot")
    resumed = 0
    try:
        entry = _ThreadEntry()
        entry.dwSize = ctypes.sizeof(_ThreadEntry)
        more = k32.Thread32First(snap, ctypes.byref(entry))
        while more:
            if entry.th32OwnerProcessID == pid:
                thread = k32.OpenThread(_THREAD_SUSPEND_RESUME, False, entry.th32ThreadID)
                if not thread:
                    raise _win_error("OpenThread")
                try:
                    if k32.ResumeThread(thread) == 0xFFFFFFFF:
                        raise _win_error("ResumeThread")
                    resumed += 1
                finally:
                    k32.CloseHandle(thread)
            more = k32.Thread32Next(snap, ctypes.byref(entry))
    finally:
        k32.CloseHandle(snap)
    return resumed


def _assign_and_resume(k32: Any, job: Any, pid: int) -> None:
    """Mete el proceso (aún suspendido) en el Job y comprueba que quedó dentro."""
    process = k32.OpenProcess(
        _PROCESS_SET_QUOTA | _PROCESS_TERMINATE | _PROCESS_QUERY_LIMITED_INFORMATION, False, pid
    )
    if not process:
        raise _win_error("OpenProcess")
    try:
        if not k32.AssignProcessToJobObject(job, process):
            raise _win_error("AssignProcessToJobObject")
        inside = ctypes.c_int(0)
        if not k32.IsProcessInJob(process, job, ctypes.byref(inside)) or not inside.value:
            raise _win_error("IsProcessInJob")
    finally:
        k32.CloseHandle(process)
    if _resume_all_threads(k32, pid) == 0:
        raise _win_error("sin hilos que reanudar")


def query_job_limits(k32: Any, job: Any) -> ExtendedLimit:
    """Lee los límites (y el pico de memoria) de un Job."""
    info = ExtendedLimit()
    if not k32.QueryInformationJobObject(
        job, _JOB_EXTENDED_LIMIT_INFORMATION, ctypes.byref(info), ctypes.sizeof(info), None
    ):
        raise _win_error("QueryInformationJobObject")
    return info


def minimal_env(extra: Mapping[str, str] | None = None) -> dict[str, str]:
    """Entorno mínimo: sin PATH del usuario, sin variables de Python, sin secretos."""
    root = os.environ.get("SYSTEMROOT", r"C:\Windows")
    env = {"SYSTEMROOT": root, "WINDIR": root, "PATH": str(Path(root) / "System32")}
    env.update(extra or {})
    return env


def _run_plain(
    args: Sequence[str], *, timeout: float, env: Mapping[str, str], cwd: Path | None
) -> ProcessResult:  # pragma: no cover - solo fuera de Windows (desarrollo)
    try:
        proc = subprocess.Popen(  # noqa: S603 - lista fija, sin shell
            list(args),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            shell=False,
            close_fds=True,
            env=dict(env),
            cwd=cwd,
            start_new_session=True,
        )
    except OSError as exc:
        raise MediaToolError("No se pudo iniciar el subproceso multimedia.") from exc
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        proc.kill()
        with contextlib.suppress(subprocess.SubprocessError):
            proc.communicate(timeout=10)
        raise MediaTimeoutError(
            f"El procesamiento superó el tiempo máximo ({timeout:.0f} s) y fue cancelado."
        ) from exc
    return ProcessResult(proc.returncode, out[:_MAX_CAPTURE], err[:_MAX_CAPTURE])


def run_in_job(
    args: Sequence[str],
    *,
    timeout: float,
    memory_limit_bytes: int,
    env: Mapping[str, str] | None = None,
    cwd: Path | None = None,
) -> ProcessResult:
    """Ejecuta ``args`` dentro de un Job Object limitado; mata el Job al vencer ``timeout``.

    Si el proceso no se puede meter en el Job, se mata ANTES de reanudarlo y se lanza
    ``MediaToolError`` (nunca se ejecuta sin aislamiento).
    """
    environment = dict(env) if env is not None else minimal_env()
    if not IS_WINDOWS:  # pragma: no cover - solo desarrollo
        return _run_plain(args, timeout=timeout, env=environment, cwd=cwd)
    k32 = _kernel32()
    job = _create_job(k32, memory_limit_bytes)
    try:
        try:
            proc = subprocess.Popen(  # noqa: S603 - lista fija, sin shell, rutas absolutas
                list(args),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                shell=False,
                close_fds=True,
                env=environment,
                cwd=cwd,
                creationflags=CREATE_SUSPENDED | CREATE_NO_WINDOW | BELOW_NORMAL_PRIORITY_CLASS,
            )
        except OSError as exc:
            raise MediaToolError("No se pudo iniciar el subproceso multimedia.") from exc
        try:
            _assign_and_resume(k32, job, proc.pid)
        except MediaToolError:
            proc.kill()  # sigue suspendido: no llegó a ejecutar nada
            with contextlib.suppress(subprocess.SubprocessError):
                proc.communicate(timeout=10)
            raise
        try:
            out, err = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            k32.TerminateJobObject(job, 1)
            with contextlib.suppress(subprocess.SubprocessError):
                proc.communicate(timeout=10)
            raise MediaTimeoutError(
                f"El procesamiento superó el tiempo máximo ({timeout:.0f} s) y fue cancelado."
            ) from exc
        peak: int | None = None
        with contextlib.suppress(MediaToolError):
            peak = int(query_job_limits(k32, job).PeakProcessMemoryUsed)
        return ProcessResult(proc.returncode, out[:_MAX_CAPTURE], err[:_MAX_CAPTURE], peak)
    finally:
        k32.CloseHandle(job)  # KILL_ON_JOB_CLOSE: no sobrevive nada del Job
