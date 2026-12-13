# Native modules

These are source packages for nine local commands. Build from the repository root with a current stable Rust toolchain, Cargo and your platform's linker. Install the Python package into an isolated environment for the cross-language examples. Cargo may need the package registry on first build. With the locked crates cached, add `--offline` to Cargo commands.

```sh
python -m pip install .
cargo build --manifest-path rust/Cargo.toml --workspace --locked
cargo test --manifest-path rust/Cargo.toml --workspace --locked
python -m unittest discover -s rust/tests -v
python examples/native_review.py
```

The example resolves the compiled binaries from Cargo metadata. For a trusted existing build use `python examples/native_review.py --bin-dir DIRECTORY`. The [Python adapter](../src/maf11/native.py) also accepts a directory directly. Its process calls inherit host permissions. Only the host chooses binaries, working directories and file arguments. Do not pass commands or filesystem paths from untrusted input.

## What runs

| Binary | Behavior and boundary |
| --- | --- |
| [router-matrix](router/src/main.rs) | Compares fixed and adaptive routes, validates decision records and replays a journal. The historical Jev profile is a verification fixture, not a live model setting. |
| [harness-memory-pilot](memory/src/main.rs) | Seeds an isolated store, resolves queries, accepts versioned corrections and reads previous revisions. |
| [harness-context](context/src/main.rs) | Resolves permitted source fragments, verifies their digests and assembles a bounded context. |
| [experience-profile](experience/src/main.rs) | Compares attempts within matching conditions and keeps unknown outcomes distinct. |
| [harness-experiments](experiments/src/main.rs) | Runs a local baseline, candidate and rollback exercise using synthetic cards. No production deployment. |
| [connector-journal](connectors/journal.rs) | Records a claim before dispatch. A repeated key recovers the original or reports a conflict. The journal never sends the request itself. |
| [registry-task-project](registry/task-projection/src/main.rs) | Separates offered options, eligibility and observed use based on request-bound receipts. |
| [pult-core](task-manager/src/main.rs) | Reads and updates a local task journal and projects task state. This is the state engine only. |
| [reels-validator](reels/validator/src/main.rs) | Checks case identity, source references and the chosen option. It does not acquire or transcribe media. |

## Check a correction

The [native example](../examples/native_review.py) creates a disposable store from public fixtures. The earlier instruction names player 2. A correction names player 3. The Rust router checks the version and its replay, then the context tool checks the file against the selected digest. The Python team compares the extracted line with the underlying bytes. A successful result references `cinema-player-v2` and `line:3`. Independent acceptance remains pending.

```sh
python examples/native_review.py --stale
```

Expect exit 2 with `source_sha_mismatch`. The old file has the same length and the same line number. It must not reach the graph. See the [integration tests](tests/test_native.py) for positive and negative inputs to all nine binaries.

## Run a single tool

```sh
cargo run --manifest-path rust/Cargo.toml --locked -p experience-profile -- rust/experience/demo/sample.json rust/experience/demo/selection.json
```

For the routing example, supply a fresh output filename on the first run. Reuse that file to replay the recorded choices.

```sh
cargo run --manifest-path rust/Cargo.toml --locked -p router-matrix -- compare rust/router/examples/drawing.json rust/router/examples/decisions.json route.json
cargo run --manifest-path rust/Cargo.toml --locked -p router-matrix -- replay route.json
```

The memory and experiment commands default to their crate directories. Set `ULTRACOOK_MEMORY_DIR` to a trusted copy of the memory crate containing its manifest and fixtures, or `ULTRACOOK_EXPERIMENT_DIR` to an existing scratch directory for experiments. Keep all working data local. The Python wheel includes only the adapter. Use a source checkout for the Cargo workspace, examples and fixtures.
