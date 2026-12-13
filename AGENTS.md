# MAF 11 repository maintenance

- Team graph, project history and the pinned bridge live in `src/maf11/`. Keep the offline example free of model calls.
- Preserve LF bytes for the pinned AIOPS files. Inspect changes to the verifier before updating any source digest.
- Check the clean, repair and timeout examples after changing the graph or bridge. Timeout must stop with exit code 2.

- Source: `src/aiops100/`; bundled normative material: `src/aiops100/resources/`.
- MUST keep English and Russian rule IDs, normative levels, module IDs and references aligned.
- MUST preserve user changes and avoid modifying external projects unless explicitly requested.
- MUST validate both bundles and run `python -m unittest discover -s tests -v` after changes.
- MUST test installer collision, symlink, and dry-run behavior when changing installation logic.
- MUST NOT claim agent compliance based on structural validation alone.
- MUST document breaking schema/CLI changes and update the changelog.
- SHOULD use the bundled SOP and QRH modules for nontrivial maintenance tasks.
- MUST report real test results and any unverified claims.
