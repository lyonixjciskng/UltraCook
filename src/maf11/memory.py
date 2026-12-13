"""Per-project learning from observed team assignments."""
from collections import Counter
import re
from .storage import canonical, digest

class History:
    def __init__(self,store,scope,kind,domain):
        self.store=store
        self.family=[scope,kind,domain]

    def key(self,axis,features):
        return digest(canonical(["maf11/roles",self.family,axis,
            features["role"],features["stage"],features["issue"]]))

    def compare(self,axis,features,options):
        history=self.store.events(self.key(axis,features))
        scores={}
        for choice in options:
            data=Counter(row["outcome"] for row in history if row["choice"]==choice)
            n=sum(data.values())
            score=(1+data["accepted"]+0.5*data["reworked"])/(n+2)
            band=("new" if not n else "limited" if n<3 else "proven" if score>=0.7
                  else "weak" if score<0.42 else "mixed")
            scores[choice]=dict(n=n,score=score,band=band)
        return scores

    def record(self,case,report,outcome,witness):
        if outcome not in ("accepted","reworked","rejected") or not re.fullmatch("[a-f0-9]{64}",witness):
            return
        nodes={n["key"]:n for n in report["records"] if n.get("evidence") and n["outcome"]=="returned"}
        for vote in report["votes"]:
            axis,key=vote["axis"],vote["key"]
            if axis=="formation":
                if outcome=="rejected":continue
                result=outcome if report["state"] in ("ready","solo") else "reworked"
                if report.get("repairs"):result="reworked"
            elif axis in ("assignment","context","tool","skill"):
                node=nodes.get(key.rsplit("_",1)[0])
                if not node or "score" not in node or node["issue"] in {"blocked","unsafe","held"}:continue
                if axis=="skill" and not node.get("skill"):continue
                if node["issue"]!="none":
                    result="rejected"
                elif outcome!="rejected":
                    result=outcome
                else:continue
            elif axis=="progress":
                if outcome=="rejected":continue
                result=outcome if report["state"]=="ready" else "reworked"
            elif axis=="recovery":
                if outcome=="rejected" or vote["choice"]=="lead":continue
                result=outcome if report["state"]=="ready" else "rejected"
            elif axis=="focus":
                node=next((v for v in nodes.values() if v["role"]==vote["choice"]),None)
                if not node or "score" not in node or outcome=="rejected" or node["issue"] in {"blocked","unsafe","held"}:continue
                result=outcome if node["issue"]=="none" else "reworked"
            else:continue
            self.store.append(digest(canonical(["team-choice",case,key])),self.key(axis,vote),
                         dict(outcome=result,choice=vote["choice"],witness=witness))
