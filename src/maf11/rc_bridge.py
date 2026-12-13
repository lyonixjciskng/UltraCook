"""Host side of the R3 single-text-file workflow. Keep folder and both pins private.

The host supplies evidence only for successful observations. It obtains review.json
and its pin from a separate reviewer. Never construct that receipt here.
"""
import hashlib
import io
import json
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path


SOURCE = Path(__file__).resolve().parents[1]
COMMIT = "7bd4d27214459080049fc2407cbd5858876bbfcb"
FILES = ("__init__.py", "cli.py", "closeout.py", "installer.py", "validation.py",
         "resources/common/closeout.schema.json", "resources/common/report.schema.json")
PIN = "d0d49add3eecb00eb526b9b8e427e65e40385692eb13f0af825b57ff68ee4d78"


def _pin_rc():
    # Ordered SHA-256 digests of the seven Git blobs the CLI actually consumes.
    digest = hashlib.sha256()
    for name in FILES:
        path = SOURCE / "aiops100" / name
        if path.resolve(strict=True) != path:
            raise ValueError("redirected AIOPS source")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    if digest.hexdigest() != PIN:
        raise ValueError(f"AIOPS source differs from {COMMIT}")


_pin_rc()
from aiops100 import cli, closeout as rc

for _name in FILES[:5]:
    _module = "aiops100" if _name == "__init__.py" else "aiops100." + _name[:-3]
    if Path(sys.modules[_module].__file__).resolve() != SOURCE / "aiops100" / _name:
        raise ImportError("AIOPS already loaded from another location")


def _write_once(path: Path, value: dict) -> str:
    raw = (json.dumps(value, ensure_ascii=False, sort_keys=True) + "\n").encode()
    if len(raw) > rc.JSON_LIMIT:
        raise ValueError("AIOPS document too large")
    try:
        with path.open("xb") as stream:
            stream.write(raw)
    except FileExistsError:
        if path.is_symlink() or path.read_bytes() != raw:
            raise ValueError(f"conflicting {path.name}, use a new revision folder")
    return hashlib.sha256(raw).hexdigest()


def _validate(data: dict, kind: str):
    rc._checked(data, rc.read_json(rc.COMMON / "closeout.schema.json"), kind)


def make_contract(folder: Path, run_id: str, executor: str, criteria: list[str],
                  artifact: str, *, revision: int = 1) -> str:
    _pin_rc()
    contract = dict(schema="aiops-task-contract/1", task_id=run_id, revision=revision,
                    executor=executor, criteria=criteria, checks=criteria, artifacts=[artifact])
    _validate(contract, "contract")
    if len({c.strip() for c in criteria}) != len(criteria):
        raise ValueError("duplicate criteria")
    rc._paths(folder, [artifact])
    folder.mkdir(parents=True, exist_ok=True)
    return _write_once(folder / "contract.json", contract)


def _separate(folder: Path, root: Path):
    if folder.resolve(strict=True).is_relative_to(root.resolve(strict=True)):
        raise ValueError("host records inside worker output")
    if root.is_junction() or root.is_symlink() or not root.is_dir():
        raise ValueError("invalid output root")


def make_closeout(folder: Path, root: Path, contract_sha: str, evidence: list[str]) -> str:
    _pin_rc()
    _separate(folder, root)
    contract, actual = rc._json_bytes(folder / "contract.json")
    if actual != contract_sha:
        raise ValueError("contract pin mismatch")
    _validate(contract, "contract")
    if not isinstance(evidence, list) or len(evidence) != len(contract["criteria"]):
        raise ValueError("one observation required per criterion")
    name, = contract["artifacts"]
    path = rc._paths(root, [name])[name]
    if not path.is_file() or path.stat().st_nlink != 1:
        raise ValueError("expected one regular output file")
    raw = path.read_bytes()
    if not raw.decode("utf-8-sig").strip() or b"\0" in raw:
        raise ValueError("expected nonempty UTF-8 text")
    report = dict(task_id=contract["task_id"], status="COMPLETE",
                  changes=[name], limitations=[], assumptions=[])
    for key, label in (("criteria", "criterion"), ("checks", "name")):
        report[key] = [{label: entry, "result": "PASS", "evidence": fact}
                       for entry, fact in zip(contract[key], evidence, strict=True)]
    if rc.report_errors(report):
        raise ValueError("invalid check evidence")
    data = dict(schema="aiops-closeout/1", revision=contract["revision"],
                contract_sha256=contract_sha, executor=contract["executor"], report=report,
                artifacts=[dict(path=name, sha256=hashlib.sha256(raw).hexdigest())])
    _validate(data, "closeout")
    return _write_once(folder / "closeout.json", data)


def verify(folder: Path, root: Path, contract_sha: str, review_sha: str) -> None:
    _pin_rc()
    _separate(folder, root)
    if not all(isinstance(pin, str) and rc.SHA.fullmatch(pin) for pin in (contract_sha, review_sha)):
        raise ValueError("two trusted SHA-256 pins required")
    args = ["verify-closeout", str(folder / "closeout.json"), "--root", str(root),
            "--contract", str(folder / "contract.json"), "--contract-sha256", contract_sha,
            "--review", str(folder / "review.json"), "--review-sha256", review_sha]
    with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as errors:
        if cli.main(args) != 0:
            raise ValueError(errors.getvalue().strip() or "AIOPS verify-closeout failed")
