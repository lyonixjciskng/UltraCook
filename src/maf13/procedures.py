"""Reviewed methods for host-selected aliases. A method never grants tool access."""
_GUIDES = {
    "general": ("Explain the result.", "Cite a concrete observation.", "Separate guesses from facts."),
    "concise_code": ("Trace callers and change the smallest complete unit.", "Check a failing case and the fix.", "Keep existing contracts."),
    "diagnose": ("Reproduce and isolate the cause.", "Verify the original failure is gone.", "A retry can hide the cause."),
    "test_first": ("Write the failing check first.", "Run it before and after the change.", "Test behavior, not a copy of the code."),
    "front_end": ("Inspect the rendered flow.", "Check narrow and wide layouts.", "A build alone cannot show clipping."),
    "write_copy": ("Keep the author’s intent and voice.", "Compare claims with the brief.", "Preserve protected wording."),
    "search_first": ("Inspect existing solutions and primary sources.", "Check applicability and date.", "A search snippet is partial evidence."),
    "seo": ("Separate discovery, indexing and visits.", "Cite the measurement for each claim.", "Do not infer leads from traffic."),
    "video_skill": ("Inspect the requested interval.", "Check frame boundaries and audio timing.", "A still misses motion."),
    "table_skill": ("Reconcile units, missing values and totals.", "Recompute independently.", "Unknown values are not zero."),
    "document_skill": ("Check the requested structure.", "Reopen the final export.", "Keep the original references."),
    "pdf_skill": ("Read the rendered pages.", "Verify page references.", "Text extraction can omit figures."),
    "slide_skill": ("Give each slide one clear point.", "Inspect the exported deck at presentation size.", "Check every label for overflow."),
    "model_3d": ("Inspect geometry and transforms.", "Check multiple views and real dimensions.", "A single view may hide defects."),
    "print_mesh": ("Inspect units, walls and mesh closure.", "Check a sliced preview.", "Only a physical trial confirms print behavior."),
}


def procedure(alias):
    if alias not in _GUIDES:
        raise ValueError("unavailable_procedure")
    action, check, pitfall = _GUIDES[alias]
    return dict(name=alias, actions=action, criteria=check, pitfalls=pitfall)
