#!/usr/bin/env python3
"""Единая кроссплатформенная обёртка интерактивного запуска сервисов.

Реализует единый контракт обработки ``Ctrl+C`` (``SIGINT``) и ``SIGTERM`` для
``run.sh``, ``run.cmd`` и ``run.ps1`` на macOS, Linux и Windows:

- без интерактивного терминала (CI, оркестратор, перенаправленный ввод/вывод
  или ``RUNNER_NO_CONFIRM=1``) на POSIX выполняет прямую подмену процесса
  через ``os.execvp``, а на Windows запускает дочернюю команду напрямую без
  лишнего диалога;
- в интерактивном терминале изолирует дочерний процесс в отдельной группе
  процессов, перехватывает случайный ``Ctrl+C``, запрашивает подтверждение
  ``Завершить работу <Имя>? [y/N]:`` и при подтверждении выполняет плавную
  остановку всей группы процессов с резервным завершением по таймауту.
"""

from __future__ import annotations

import argparse
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Sequence

DEFAULT_SHUTDOWN_TIMEOUT = 5.0
POLL_INTERVAL_SECONDS = 0.1
YES_ANSWERS = frozenset({"y", "yes", "д", "да"})


class _ExternalStop(BaseException):
    """Внутреннее прерывание ожидания ввода при внешнем SIGTERM."""


def _is_interactive() -> bool:
    """Проверить, запущен ли сценарий в живом интерактивном терминале."""
    no_confirm = os.environ.get("RUNNER_NO_CONFIRM", "").strip().lower()
    if no_confirm in {"1", "true", "yes"}:
        return False
    return bool(sys.stdin.isatty() and sys.stdout.isatty())


def _is_positive_answer(answer: str) -> bool:
    """Вернуть True только для явного подтверждения остановки."""
    return answer.strip().lower() in YES_ANSWERS


def _read_confirmation(service_name: str) -> bool:
    """Показать запрос подтверждения и прочитать ответ пользователя."""
    sys.stdout.write(f"\nЗавершить работу {service_name}? [y/N]: ")
    sys.stdout.flush()
    try:
        line = sys.stdin.readline()
    except (EOFError, OSError, KeyboardInterrupt):
        return False
    if not line:
        return False
    return _is_positive_answer(line)


def _kill_windows_tree(pid: int) -> None:
    """Принудительно завершить дерево процессов Windows по корневому PID."""
    subprocess.run(
        ["taskkill", "/PID", str(pid), "/T", "/F"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )


def _terminate_process_group(
    proc: subprocess.Popen[bytes],
    shutdown_timeout: float,
) -> None:
    """Плавно остановить всю группу дочерних процессов, с эскалацией по таймауту."""
    if proc.poll() is not None:
        return

    if os.name == "nt":
        ctrl_break = getattr(signal, "CTRL_BREAK_EVENT", None)
        if ctrl_break is not None:
            try:
                proc.send_signal(ctrl_break)
            except OSError:
                pass
        else:
            proc.terminate()
        try:
            proc.wait(timeout=shutdown_timeout)
            return
        except subprocess.TimeoutExpired:
            _kill_windows_tree(proc.pid)
            try:
                proc.wait(timeout=2.0)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
            return

    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    except OSError:
        proc.terminate()

    deadline = time.monotonic() + shutdown_timeout
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            return
        time.sleep(POLL_INTERVAL_SECONDS)

    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        return
    except OSError:
        proc.kill()
    proc.wait()


def _run_non_interactive(cmd: list[str]) -> int:
    """Запустить команду без подтверждения (для оркестраторов и CI)."""
    if os.name != "nt":
        os.execvp(cmd[0], cmd)
    completed = subprocess.run(cmd, check=False)
    return completed.returncode


def _run_interactive(
    cmd: list[str],
    service_name: str,
    shutdown_timeout: float,
) -> int:
    """Запустить команду под защитой диалога подтверждения при Ctrl+C."""
    popen_kwargs: dict[str, object] = {}
    if os.name == "nt":
        popen_kwargs["creationflags"] = getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0
        )
    else:
        popen_kwargs["start_new_session"] = True

    proc = subprocess.Popen(cmd, **popen_kwargs)  # noqa: S603

    state = {"sigint": False, "sigterm": False, "in_prompt": False}

    def on_sigint(_signum: int, _frame: object) -> None:
        if not state["in_prompt"]:
            state["sigint"] = True

    def on_sigterm(_signum: int, _frame: object) -> None:
        state["sigterm"] = True
        if state["in_prompt"]:
            raise _ExternalStop()

    prev_int = signal.signal(signal.SIGINT, on_sigint)
    prev_term = signal.signal(signal.SIGTERM, on_sigterm)

    try:
        while True:
            if state["sigterm"]:
                sys.stdout.write(
                    f"\n→ Получен SIGTERM, останавливаю {service_name} "
                    f"(PID {proc.pid})...\n"
                )
                sys.stdout.flush()
                _terminate_process_group(proc, shutdown_timeout)
                sys.stdout.write(f"✅ {service_name} остановлен.\n")
                sys.stdout.flush()
                return 0

            if state["sigint"]:
                state["sigint"] = False
                state["in_prompt"] = True
                signal.signal(signal.SIGINT, signal.SIG_IGN)
                confirmed = False
                try:
                    confirmed = _read_confirmation(service_name)
                except _ExternalStop:
                    state["sigterm"] = True
                    continue
                finally:
                    state["in_prompt"] = False
                    signal.signal(signal.SIGINT, on_sigint)

                if confirmed:
                    sys.stdout.write(
                        f"→ Корректная остановка {service_name} "
                        f"(PID {proc.pid})...\n"
                    )
                    sys.stdout.flush()
                    _terminate_process_group(proc, shutdown_timeout)
                    sys.stdout.write(f"✅ {service_name} остановлен.\n")
                    sys.stdout.flush()
                    return 0

                if proc.poll() is None:
                    sys.stdout.write(f"→ Продолжаю работу {service_name}.\n")
                    sys.stdout.flush()

            rc = proc.poll()
            if rc is not None:
                return rc

            try:
                proc.wait(timeout=POLL_INTERVAL_SECONDS)
            except subprocess.TimeoutExpired:
                continue
    finally:
        signal.signal(signal.SIGINT, prev_int)
        signal.signal(signal.SIGTERM, prev_term)
        if proc.poll() is None:
            _terminate_process_group(proc, shutdown_timeout)


def _parse_args(argv: Sequence[str] | None) -> tuple[argparse.Namespace, list[str]]:
    parser = argparse.ArgumentParser(
        description="Единая обёртка запуска с подтверждением остановки по Ctrl+C."
    )
    parser.add_argument(
        "--name",
        default=os.environ.get("RUNNER_SERVICE_NAME") or Path.cwd().name,
        help="Отображаемое имя сервиса в диалоге подтверждения.",
    )
    parser.add_argument(
        "--shutdown-timeout",
        type=float,
        default=float(
            os.environ.get("RUNNER_SHUTDOWN_TIMEOUT", DEFAULT_SHUTDOWN_TIMEOUT)
        ),
        help="Время ожидания плавной остановки в секундах до принудительного завершения.",
    )
    parser.add_argument(
        "command",
        nargs=argparse.REMAINDER,
        help="Команда запуска после разделителя --.",
    )
    args = parser.parse_args(argv)
    cmd = list(args.command)
    if cmd and cmd[0] == "--":
        cmd = cmd[1:]
    if not cmd:
        parser.error("не указана команда запуска после '--'")
    if args.shutdown_timeout <= 0:
        parser.error("--shutdown-timeout должен быть больше 0")
    return args, cmd


def main(argv: Sequence[str] | None = None) -> int:
    """Точка входа CLI."""
    args, cmd = _parse_args(argv)
    if not _is_interactive():
        return _run_non_interactive(cmd)
    return _run_interactive(cmd, args.name, args.shutdown_timeout)


if __name__ == "__main__":
    raise SystemExit(main())
