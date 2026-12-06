"""
@file backend.py
@description Search backends for the native FileFinder app. Builds fd, ripgrep, fzf and
FSearch commands, runs them as argument lists (never through a shell) and parses their output.
Has no GTK dependency so it can be tested headlessly.
"""

from __future__ import annotations

import os
import re
import selectors
import shlex
import shutil
import signal
import subprocess
import threading
import time
from dataclasses import dataclass
from typing import Callable, Mapping

ENGINES: tuple[str, ...] = ("fd", "fdfind", "rg", "fzf", "fsearch")
ENGINE_LABELS: dict[str, str] = {
    "fd": "fd",
    "fdfind": "fdfind (Ubuntu's name for fd)",
    "rg": "ripgrep (rg)",
    "fzf": "fzf (fuzzy filter)",
    "fsearch": "FSearch (GUI)",
}
MAX_RESULTS = 5000
FSEARCH_FLATPAK_ID = "io.github.cboxdoerfer.FSearch"

Argv = tuple[str, ...]
Tools = Mapping[str, Argv]


@dataclass(frozen=True)
class SearchCommand:
    label: str
    description: str
    steps: tuple[Argv, ...]
    launch_only: bool = False

    @property
    def display(self) -> str:
        """Shell-style text for showing the command; steps joined by pipes."""
        return " | ".join(shlex.join(step) for step in self.steps)


@dataclass(frozen=True)
class SearchResult:
    paths: list[str]
    truncated: bool
    error: str | None = None
    stopped: bool = False


def _is_fd(path: str) -> bool:
    """Ubuntu ships an unrelated 'fd' file manager at /usr/bin/fd, so verify the version output."""
    try:
        proc = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return False
    words = proc.stdout.split()
    return proc.returncode == 0 and bool(words) and words[0] in ("fd", "fdfind")


def resolve_tools() -> dict[str, Argv]:
    """Maps each engine to the argv prefix that runs it. Engines that are not installed are omitted."""
    tools: dict[str, Argv] = {}
    for engine in ("fd", "fdfind"):
        path = shutil.which(engine)
        if path and _is_fd(path):
            tools[engine] = (path,)
    if "fd" not in tools and "fdfind" in tools:
        tools["fd"] = tools["fdfind"]
    for engine in ("rg", "fzf", "fsearch"):
        path = shutil.which(engine)
        if path:
            tools[engine] = (path,)
    if "fsearch" not in tools and shutil.which("flatpak"):
        tools["fsearch"] = ("flatpak", "run", FSEARCH_FLATPAK_ID)
    return tools


def _escape_glob(text: str) -> str:
    return re.sub(r"([\[\]{}*?\\])", r"\\\1", text)


def build_commands(engine: str, query: str, search_dir: str, tools: Tools | None = None) -> list[SearchCommand]:
    """Returns the clickable command presets for an engine. Tools missing from `tools` fall back to the bare name."""
    tools = tools or {}
    text = query.strip()
    folder = os.path.expanduser(search_dir.strip() or "~")
    if engine in ("fd", "fdfind"):
        return _fd_commands(text, folder, tools.get(engine, (engine,)))
    if engine == "rg":
        return _rg_commands(text, folder, tools.get("rg", ("rg",)))
    if engine == "fzf":
        fd_exe = tools.get("fd") or tools.get("fdfind") or ("fd",)
        return _fzf_commands(text, folder, fd_exe, tools.get("rg", ("rg",)), tools.get("fzf", ("fzf",)))
    if engine == "fsearch":
        return _fsearch_commands(text, tools.get("fsearch", ("fsearch",)))
    raise ValueError(f"Unknown engine: {engine}")


def _fd_commands(text: str, folder: str, exe: Argv) -> list[SearchCommand]:
    # "--" stops option parsing so a query beginning with "-" is treated as the pattern.
    pattern: tuple[str, ...] = ("-F", "-i", "--", text) if text else (".",)
    return [
        SearchCommand("Names contain", "Files and folders whose name contains the text (case-insensitive).", ((*exe, "-H", *pattern, folder),)),
        SearchCommand("Files only", "Same search, limited to regular files.", ((*exe, "-H", "-t", "f", *pattern, folder),)),
        SearchCommand("Folders only", "Same search, limited to directories.", ((*exe, "-H", "-t", "d", *pattern, folder),)),
    ]


def _rg_commands(text: str, folder: str, exe: Argv) -> list[SearchCommand]:
    name_args: tuple[str, ...] = ("--iglob", f"*{_escape_glob(text)}*") if text else ()
    commands = [
        SearchCommand(
            "Filenames contain",
            "Lists files (hidden included) whose name matches the text.",
            ((*exe, "--files", "--hidden", *name_args, folder),),
        )
    ]
    if text:
        commands.append(
            SearchCommand(
                "File contents contain",
                "Lists files whose contents contain the text (case-insensitive, fixed string).",
                ((*exe, "-l", "-i", "-F", "--hidden", "-e", text, folder),),
            )
        )
    return commands


def _fzf_commands(text: str, folder: str, fd_exe: Argv, rg_exe: Argv, fzf_exe: Argv) -> list[SearchCommand]:
    filter_arg = f"--filter={text}"
    return [
        SearchCommand(
            "Fuzzy-match fd list",
            "Lists everything with fd, then ranks it with fzf --filter.",
            ((*fd_exe, "-H", ".", folder), (*fzf_exe, filter_arg)),
        ),
        SearchCommand(
            "Fuzzy-match ripgrep file list",
            "Lists files with ripgrep, then ranks them with fzf --filter.",
            ((*rg_exe, "--files", "--hidden", folder), (*fzf_exe, filter_arg)),
        ),
    ]


def _fsearch_commands(text: str, exe: Argv) -> list[SearchCommand]:
    commands: list[SearchCommand] = []
    if text:
        commands.append(
            SearchCommand(
                "Open FSearch with query",
                "Opens FSearch with the text already in its search box. Results appear in FSearch.",
                ((*exe, f"--search={text}"),),
                launch_only=True,
            )
        )
    commands.append(SearchCommand("Open FSearch", "Opens FSearch without a query.", ((*exe,),), launch_only=True))
    return commands


def parse_output(text: str, limit: int = MAX_RESULTS) -> tuple[list[str], bool]:
    """Splits command output into paths. Returns the first `limit` paths and whether more were dropped."""
    lines = [line for line in text.split("\n") if line]
    return lines[:limit], len(lines) > limit


def _stream_output(
    proc: subprocess.Popen, limit: int, on_paths: Callable[[list[str]], None]
) -> tuple[list[str], bool, bytes]:
    paths: list[str] = []
    batch: list[str] = []
    pending = b""
    stderr = bytearray()
    truncated = False
    next_update = time.monotonic() + 0.1

    def add_line(line: bytes) -> None:
        nonlocal truncated
        if not line:
            return
        if len(paths) >= limit:
            truncated = True
            return
        path = line.decode("utf-8", errors="replace")
        paths.append(path)
        batch.append(path)

    assert proc.stdout is not None and proc.stderr is not None
    with selectors.DefaultSelector() as selector:
        selector.register(proc.stdout, selectors.EVENT_READ, "stdout")
        selector.register(proc.stderr, selectors.EVENT_READ, "stderr")
        while selector.get_map():
            timeout = max(0, next_update - time.monotonic()) if batch else None
            for key, _ in selector.select(timeout):
                chunk = os.read(key.fd, 65536)
                if not chunk:
                    selector.unregister(key.fileobj)
                    key.fileobj.close()
                    if key.data == "stdout":
                        add_line(pending)
                        pending = b""
                elif key.data == "stderr":
                    stderr.extend(chunk)
                else:
                    lines = (pending + chunk).split(b"\n")
                    pending = lines.pop()
                    for line in lines:
                        add_line(line)
            if batch and time.monotonic() >= next_update:
                on_paths(batch)
                batch = []
                next_update = time.monotonic() + 0.1
        if batch:
            on_paths(batch)
    proc.wait()
    return paths, truncated, bytes(stderr)


class SearchJob:
    """One running pipeline that can be paused (SIGSTOP), resumed (SIGCONT) or stopped (SIGKILL) from another thread."""

    def __init__(self, command: SearchCommand) -> None:
        self.command = command
        self._lock = threading.Lock()
        self._procs: list[subprocess.Popen] = []
        self._paused = False
        self._stopped = False

    @property
    def paused(self) -> bool:
        return self._paused

    def _signal_all(self, sig: int) -> None:
        for proc in self._procs:
            proc.send_signal(sig)

    def pause(self) -> None:
        with self._lock:
            if self._stopped or self._paused:
                return
            self._paused = True
            self._signal_all(signal.SIGSTOP)

    def resume(self) -> None:
        with self._lock:
            if self._stopped or not self._paused:
                return
            self._paused = False
            self._signal_all(signal.SIGCONT)

    def stop(self) -> None:
        with self._lock:
            if self._stopped:
                return
            self._stopped = True
            self._paused = False
            # A stopped process cannot act on SIGKILL until it is continued.
            self._signal_all(signal.SIGCONT)
            self._signal_all(signal.SIGKILL)

    def run(
        self, limit: int = MAX_RESULTS, on_paths: Callable[[list[str]], None] | None = None
    ) -> SearchResult:
        """Runs the command's pipes in order and returns the matching paths. Blocks until finished or stopped."""
        if self.command.launch_only:
            raise ValueError("launch-only commands are started with launch_command()")
        previous_out = None
        step: Argv = self.command.steps[0]
        try:
            for index, step in enumerate(self.command.steps):
                is_last = index == len(self.command.steps) - 1
                proc = subprocess.Popen(
                    step,
                    stdin=previous_out,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE if is_last else subprocess.DEVNULL,
                )
                if previous_out is not None:
                    previous_out.close()
                with self._lock:
                    self._procs.append(proc)
                    if self._stopped:
                        proc.kill()
                    elif self._paused:
                        proc.send_signal(signal.SIGSTOP)
                previous_out = proc.stdout
        except OSError as exc:
            self.stop()
            missing = exc.filename or step[0]
            return SearchResult([], False, f"Could not start '{missing}' ({exc.strerror}). See PREREQUISITES.md.")
        if on_paths is None:
            out, err = self._procs[-1].communicate()
            paths, truncated = parse_output(out.decode("utf-8", errors="replace"), limit)
        else:
            paths, truncated, err = _stream_output(self._procs[-1], limit, on_paths)
        for proc in self._procs[:-1]:
            proc.wait()

        if self._stopped:
            return SearchResult(paths, truncated, None, stopped=True)
        returncode = self._procs[-1].returncode
        # fd, rg and fzf exit 1 for "no matches", and fd/rg can exit non-zero while still printing results.
        error = None
        if returncode not in (0, 1) and not paths:
            detail = err.decode("utf-8", errors="replace").strip().splitlines()
            error = detail[-1] if detail else f"{self.command.label} failed (exit {returncode})."
        return SearchResult(paths, truncated, error)


def run_search(command: SearchCommand, limit: int = MAX_RESULTS) -> SearchResult:
    """Runs a list-producing command to completion and returns the matching paths."""
    return SearchJob(command).run(limit)


def launch_command(command: SearchCommand) -> str | None:
    """Starts a GUI command detached from FileFinder. Returns an error message, or None on success."""
    try:
        subprocess.Popen(
            command.steps[0],
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError as exc:
        return f"Could not launch '{command.steps[0][0]}' ({exc.strerror})."
    return None
