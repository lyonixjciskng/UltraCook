"""Local host example. Exercise a real board and two independent catalog checks."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from maf11.storage import digest
from maf12.board import fingerprint
from . import Board, run_step
from .safe_io import atomic, read


def run(sources):
    rules = {lang: text.splitlines() for lang, text in sources.items()}
    criteria = {"count": "Check both counts", "members": "Verify ID membership and uniqueness"}
    print("Ultra Cook 13.2 / Persistent / local catalog checks")
    with TemporaryDirectory() as temp, ThreadPoolExecutor(max_workers=1) as pool:
        root = Path(temp).resolve()
        owner = dict(parent=uuid4().hex, session_id=str(uuid4()), turn_id=str(uuid4()),
                     workspace=str(root), revision=1, protected=False, writable=False)
        assignments = {}

        def worker(key):
            # The worker can propose a result. Only the host checks it.
            answer = ({lang: len(rows) for lang, rows in rules.items()} if key == "count"
                      else sorted(set(rules["en"])) == sorted(set(rules["ru"])))
            atomic(root / key / "outcome.json", {"answer": answer})

        def start(spec):
            key = spec["key"]
            (root / key).mkdir(exist_ok=True)
            assignments[key] = (uuid4().hex, fingerprint(spec))
            pool.submit(worker, key)

        def observe(key):
            path = root / key / "outcome.json"
            if not path.is_file():
                return None
            case, binding = assignments[key]
            answer = read(path)["answer"]
            if key == "count":
                expected = {lang: len(text.splitlines()) for lang, text in sources.items()}
                valid = answer == expected and expected["en"] == expected["ru"]
            else:
                left, right = rules["en"], rules["ru"]
                valid = answer is True and sorted(left) == sorted(right) and len(set(left)) == len(left)
            if not valid:
                return dict(state="rejected", case=case, binding=binding, error="catalog_mismatch")
            text = str(answer)
            return dict(state="accepted", case=case, binding=binding, covers=[key],
                        witness=fingerprint([binding, rules, answer]), result=text,
                        sha256=digest(text.encode()))

        board = Board(root, owner, start, observe, requirements=criteria,
                      authorize=lambda task, check, outputs, profile: not outputs and task in criteria)
        for key in criteria:
            row = run_step(board, key, key, criteria[key], covers=[key], wait=10,
                           after=["count"] if key == "members" else [])
            if row["state"] != "accepted":
                print("NEEDS_LEAD", row.get("error", row["state"]))
                return 2
            print(key, row["wake"]["mode"], row["advice"]["choice"],
                  "remaining", row["remaining"], sep=" / ")
        print("Board", board.finish(), "/ independent review pending")
        return 0
