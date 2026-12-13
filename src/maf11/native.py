"""Run a trusted local Rust workspace through its JSON interfaces."""
import json
import os
from pathlib import Path
import subprocess

from .storage import canonical


class NativeError(RuntimeError):
    """The native process could not produce a usable result."""


class Native:
    """The host chooses the executable, arguments and sandbox. Never accept them from a worker."""

    def __init__(self, directory):
        self.directory = Path(directory).resolve(strict=True)
        if not self.directory.is_dir():
            raise NotADirectoryError(self.directory)

    @classmethod
    def from_workspace(cls, workspace, *, release=False):
        manifest = Path(workspace).resolve(strict=True) / "Cargo.toml"
        result = subprocess.run(
            ["cargo", "metadata", "--offline", "--locked", "--format-version", "1",
             "--no-deps", "--manifest-path", str(manifest)],
            check=True, stdout=subprocess.PIPE, timeout=30
        )
        target = Path(json.loads(result.stdout)["target_directory"])
        return cls(target / ("release" if release else "debug"))

    def run(self, tool, *arguments, payload=None, cwd=None, timeout=30, **directories):
        if not tool or not tool.isascii() or not tool.replace("-", "").isalnum():
            raise ValueError("invalid native tool name")
        path = self.directory / (tool + (".exe" if os.name == "nt" else ""))
        if not path.is_file() or path.resolve() != path:
            raise NativeError(f"Missing or redirected native tool: {tool}")
        if directories.keys() - {"ULTRACOOK_MEMORY_DIR", "ULTRACOOK_EXPERIMENT_DIR"}:
            raise ValueError("unexpected workspace setting")
        result = subprocess.run(
            [path, *arguments], cwd=cwd,
            input=b"" if payload is None else canonical(payload),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout,
            env={**os.environ, **{k: str(v) for k, v in directories.items()}}
        )
        if result.returncode:
            raise NativeError(f"{tool} exited {result.returncode}", result.stderr, result.stdout)
        return result.stdout

    def json(self, tool, *arguments, **kwargs):
        try:
            return json.loads(self.run(tool, *arguments, **kwargs))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise NativeError(f"Expected JSON from {tool}") from error
