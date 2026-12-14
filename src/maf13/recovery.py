"""Reconcile trusted host observations without issuing or repeating an operation."""
import re

from maf11.storage import require
from maf12.board import TERMINAL, fingerprint


def interrupted(spec, case, *, stopped, read_only, external_effects, evidence_sha256):
    """Translate a verified host interruption into an observation for Board.

    The host authenticates the assignment, case, full activity log, worker shutdown
    and capability restrictions. Never pass a worker's self-assessment here.
    """
    require(re.fullmatch("[a-f0-9]{32}", case), "invalid_case")
    report = dict(state="unknown", case=case, binding=fingerprint(spec),
                  error="interrupted_effects_uncertain")
    if stopped is not True:
        return report
    require(re.fullmatch("[a-f0-9]{64}", evidence_sha256), "missing_stop_proof")
    report.update(quiescent=True, recovery_sha256=evidence_sha256)
    if (not spec["outputs"] and read_only is True
            and type(external_effects) is int and external_effects == 0):
        report.update(state="failed", error="interrupted_readonly", recoverable=True)
    return report


def reconcile(row, report):
    """Never infer that a missing reply or a bare failure confirms zero effects."""
    status = report["state"]
    if row.get("case") and report.get("case", row["case"]) != row["case"]:
        return row
    if report.get("recoverable") or report.get("quiescent"):
        require(re.fullmatch("[a-f0-9]{64}", report.get("recovery_sha256", ""))
                and re.fullmatch("[a-f0-9]{32}", report.get("case", "")), "missing_stop_proof")
    if report.get("recoverable"):
        require(status == "failed" and report.get("error") == "interrupted_readonly"
                and report["recoverable"] is True and not row["outputs"], "not_recoverable")
    if row["state"] == "unknown" and status not in {"accepted", "unknown"}:
        if (status not in TERMINAL or not (report.get("settled") is True or report.get("recoverable"))
                or not re.fullmatch("[a-f0-9]{32}", report.get("case", ""))):
            return row
    fields = {"state", "case", "witness", "artifact", "sha256", "review_flags"}
    transient = {"error", "diagnostic", "recoverable", "quiescent", "recovery_sha256", "settled"}
    if status != "accepted":
        fields.update(transient)
    updated = {k: v for k, v in row.items() if k not in transient}
    updated.update({k: report[k] for k in fields if k in report})
    return updated


def confirm(row, fresh, flag):
    """Require the same host-verified stop on the exact assignment at dispatch."""
    require(row.get(flag) is True and row.get("recovery_sha256") and row.get("case")
            and fresh and fresh.get(flag) is True
            and all(fresh.get(k) == row.get(k)
                    for k in ("state", "binding", "case", "error", "recovery_sha256")),
            "changed_stop_proof")
    if flag == "recoverable":
        # A conflicting host measurement takes precedence over an old approval.
        if "external_effects" in fresh:
            require(type(fresh["external_effects"]) is int and fresh["external_effects"] == 0,
                    "unmeasured_effects")
        require(all(fresh[k] is True for k in ("quiescent", "stopped", "read_only") if k in fresh),
                "changed_stop_proof")
