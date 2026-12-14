"""Host-supplied execution with a separate decision at each stage."""
from maf11 import graph
from maf11.storage import require

from . import freehand, routing


class Matrix:
    def __init__(self, store, project, kind, domain):
        self.book = routing.Book(store, project, [kind, domain])
        self.kind, self.domain = kind, domain

    def run(self, stages, goal, checks, *, worker, choose=None, sources=None,
            protected=False, model=None, shell=None, select=None, invoke=None,
            persist=None):
        """Route trusted host inputs. The caller owns all permissions and final review."""
        if protected:
            return dict(state="solo", stages=[], shell=[])
        stages = tuple(stages)
        require(isinstance(goal, str) and goal.strip() and isinstance(checks, (tuple, list))
                and checks and all(isinstance(c, str) and c.strip() for c in checks), "missing_contract")
        require(not any(s.startswith("independent") for s in stages[:-1]), "early_final_review")
        checks = list(checks)
        sources = dict(sources or {})
        require(all(isinstance(v, str) for v in sources.values()), "invalid_sources")
        tools = []

        def decide(key, stage, previous):
            options = routing.offers(stage, private=False,
                                     parallel=select is not None and invoke is not None,
                                     shell=model is not None and shell is not None)
            stats = self.book.stats(stage, options)
            ratings = {k: v["band"] for k, v in stats.items()}
            preferred = "structured" if stage.startswith("verify_") else options[0]
            default = self.book.default(stage, options, preferred)
            if len(options) == 1:
                choice, origin = options[0], "required"
            elif choose is None:
                choice, origin = default, "local_history"
            else:
                choice = choose(dict(stage=stage, options=tuple(options), ratings=ratings.copy(),
                                     prior="available" if previous else "start"))
                origin = "selector"
            require(choice in options, "mode_not_admitted")
            return dict(choice=choice, origin=origin, options=options, ratings=ratings,
                        samples=sum(row["n"] for row in stats.values()))

        def execute(key, stage, mode, previous):
            if stage.startswith("independent"):
                return dict(handoff=True, finding=previous["finding"] if previous else "")
            job = dict(stage=stage, mode=mode, goal=goal, checks=checks.copy(),
                       sources=sources.copy(), previous=previous.copy() if previous else None)
            if mode == "freehand":
                trace = []
                tools.append(dict(stage=stage, trace=trace))
                files = {f"source{i}": value for i, value in enumerate(sources.values())}
                notes = previous["finding"] if previous else ""
                save = None if persist is None else lambda i, event: persist(stage, i, event)
                result, _ = freehand.cycle(f"{goal}\nStep: {stage}", checks, files, notes,
                                           model, shell, trace=trace, persist=save)
            elif mode == "swarm":
                if previous:
                    job["sources"]["prior_finding"] = previous["finding"]
                spec = dict(text=f"{goal}\nStep: {stage}", domain=self.domain, kind=self.kind,
                            flags=[], parallel=True, checks=checks.copy(), sources=job["sources"])
                report = graph.execute(spec, select, invoke)
                if report["state"] != "ready":
                    return dict(gap=True, team=report, finding="Team review needs the lead")
                result = dict(team=report, finding="\n".join(
                    data["finding"] for data in report["branches"].values()))
            else:
                result = worker(job)
                if mode == "structured" or stage.startswith("verify_"):
                    observed = result.get("checks")
                    require(isinstance(observed, dict) and
                            set(observed) == {f"c{i}" for i in range(1, len(checks)+1)} and
                            all(isinstance(text, str) and text.strip() for text in observed.values()),
                            "incomplete_checks")
            require(isinstance(result.get("finding"), str) and result["finding"].strip(), "missing_finding")
            return result

        rows = routing.run(stages, decide, execute)
        ready = all(r["state"] == "returned" and not r["result"].get("gap") for r in rows)
        return dict(state="pending_review" if ready else "needs_lead", stages=rows, shell=tools)
