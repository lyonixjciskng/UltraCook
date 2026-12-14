"""Install or check project-local Ultra Cook skills. Preview by default."""
import argparse
from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory


SOURCE = Path(__file__).resolve().parents[1] / "skills"
# Place the metadata first, then the entry point.
FILES = ("agents/openai.yaml", "SKILL.md")
# Exact files from v13.2.0. Only its entry point changed in 13.3.
PREVIOUS = {
    "agents/openai.yaml": "6c86c617f11f74990a1801c1817dea6c123bc86f57b5ce444746921658d25fa7",
    "SKILL.md": "43250b8406e8f681eaa12404c6704c3832bd6bd9c1e1846b7135880efbaeca23",
}


def local(path):
    if path.is_symlink() or path.is_junction():
        raise ValueError(f"redirected path: {path}")
    return path


def contents(folder):
    local(folder)
    if folder.resolve(strict=True) != folder or not folder.is_dir():
        raise ValueError(f"expected a local skill directory: {folder}")
    if {p.name for p in folder.iterdir()} != {"agents", "SKILL.md"}:
        raise ValueError(f"unexpected skill contents: {folder}")
    agents = local(folder / "agents")
    if not agents.is_dir() or {p.name for p in agents.iterdir()} != {"openai.yaml"}:
        raise ValueError(f"unexpected skill metadata: {agents}")
    data = {}
    for name in FILES:
        path = local(folder / name)
        if not path.is_file() or path.resolve(strict=True) != path:
            raise ValueError(f"expected a regular skill file: {path}")
        data[name] = path.read_bytes()
    return data


def hashes(files):
    return {name: sha256(value).hexdigest() for name, value in files.items()}


def write_skill(dest, data, previous):
    parent = dest.parent
    parent.mkdir(parents=True, exist_ok=True)
    if parent.resolve(strict=True) != parent:
        raise ValueError("project skills directory changed")
    # Stage outside the skill search path. Do not expose a partial entry point.
    with TemporaryDirectory(dir=parent.parent) as temp:
        staging = Path(temp) / dest.name
        (staging / "agents").mkdir(parents=True)
        for name, value in data.items():
            with (staging / name).open("xb") as stream:
                stream.write(value)
        if contents(staging) != data or local(dest).resolve() != dest:
            raise ValueError("skill copy or destination changed")
        if previous is None:
            if dest.exists():
                raise ValueError(f"destination appeared: {dest}")
            staging.rename(dest)
        else:
            if contents(dest) != previous:
                raise ValueError(f"skill changed during upgrade: {dest}")
            (staging / "SKILL.md").replace(dest / "SKILL.md")
    if contents(dest) != data:
        raise OSError(f"copy check failed: {dest}")


def setup(project, *, apply=False, with_ui=False, upgrade=False, check=False):
    if check and (apply or upgrade):
        raise ValueError("use --check separately from --apply or --upgrade")
    root = local(project.expanduser()).resolve(strict=True)
    if not root.is_dir() or root in (Path.home().resolve(), Path(root.anchor)):
        raise ValueError("choose an existing project directory, not your home or a filesystem root")
    parent = local(local(root / ".agents") / "skills")
    # Preflight every selected skill before writing the first one.
    plan = []
    for skill in (("ultracook", "ultracook-ui") if with_ui else ("ultracook",)):
        dest = local(parent / skill)
        data = contents(SOURCE / skill)
        previous = contents(dest) if dest.exists() else None
        if check and previous != data:
            raise ValueError(f"missing or different skill: {dest}")
        if previous is not None and previous != data:
            if (not upgrade or skill != "ultracook" or hashes(previous) != PREVIOUS
                    or previous["agents/openai.yaml"] != data["agents/openai.yaml"]):
                raise ValueError(f"existing destination differs, nothing replaced: {dest}")
        plan.append((dest, data, previous))

    results = []
    for dest, data, previous in plan:
        if previous == data:
            state = "verified" if check else "already installed"
        elif not apply:
            state = "preview upgrade" if previous else "preview"
        else:
            write_skill(dest, data, previous)
            state = "upgraded" if previous else "installed"
        results.append((state, dest, hashes(data)))
    return results


def install(project, apply):
    """Keep the original single-skill interface."""
    state, dest, _ = setup(project, apply=apply)[0]
    return state, dest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True, help="existing target project root")
    parser.add_argument("--with-ui", action="store_true", help="also include ultracook-ui")
    parser.add_argument("--upgrade", action="store_true", help="allow an unmodified v13.2.0 to be upgraded")
    parser.add_argument("--check", action="store_true", help="verify installed files against this source without writing")
    parser.add_argument("--apply", action="store_true", help="write after checking all selected destinations")
    args = parser.parse_args()
    try:
        results = setup(**vars(args))
    except (OSError, ValueError, RuntimeError) as error:
        print(f"Ultra Cook setup stopped: {error}", file=sys.stderr)
        return 2
    for state, dest, digests in results:
        print(f"Ultra Cook {state}: {dest}")
        for name, digest in digests.items():
            print(f"  {digest}  {name}" if args.check else f"  {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
