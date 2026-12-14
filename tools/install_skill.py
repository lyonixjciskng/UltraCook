"""Copy the Ultra Cook skill into one existing Codex project. Preview by default."""
import argparse
from pathlib import Path
import sys


SOURCE = Path(__file__).resolve().parents[1] / "skills" / "ultracook"
# Place the metadata first, then the entry point.
FILES = ("agents/openai.yaml", "SKILL.md")


def local(path):
    if path.is_symlink() or path.is_junction():
        raise ValueError(f"redirected path: {path}")
    return path


def install(project, apply):
    root = local(project.expanduser()).resolve(strict=True)
    if not root.is_dir() or root in (Path.home().resolve(), Path(root.anchor)):
        raise ValueError("choose an existing project directory, not your home or a filesystem root")
    parent = local(local(root / ".agents") / "skills")
    dest = local(parent / "ultracook")
    data = {}
    for name in FILES:
        src = SOURCE / name
        if src.resolve(strict=True) != src or not src.is_file():
            raise ValueError(f"expected a regular skill file: {name}")
        data[name] = src.read_bytes()

    if dest.exists():
        if dest.is_dir() and {p.name for p in dest.iterdir()} == {"agents", "SKILL.md"}:
            agents = local(dest / "agents")
            if (agents.is_dir() and {p.name for p in agents.iterdir()} == {"openai.yaml"}
                    and all(local(dest / name).is_file()
                            and (dest / name).read_bytes() == data[name] for name in FILES)):
                return "already installed", dest
        raise ValueError(f"existing destination differs, nothing replaced: {dest}")
    if not apply:
        return "preview", dest

    parent.mkdir(parents=True, exist_ok=True)
    if parent.resolve(strict=True) != parent:
        raise ValueError("project skills directory changed")
    dest.mkdir()
    (dest / "agents").mkdir()
    for name, contents in data.items():
        with (dest / name).open("xb") as stream:
            stream.write(contents)
        if (dest / name).read_bytes() != contents:
            raise OSError(f"copy check failed: {name}")
    return "installed", dest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True, help="existing target project root")
    parser.add_argument("--apply", action="store_true", help="write the two files")
    args = parser.parse_args()
    try:
        state, dest = install(args.project, args.apply)
    except (OSError, ValueError, RuntimeError) as error:
        print(f"Ultra Cook setup stopped: {error}", file=sys.stderr)
        return 2
    print(f"Ultra Cook {state}: {dest}")
    for name in FILES:
        print(f"  {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
