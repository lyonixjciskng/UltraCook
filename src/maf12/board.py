"""Durable, one-flight-at-a-time handoff. A reservation always precedes a real launch."""
import hashlib
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from uuid import UUID

from contextlib import closing, contextmanager
from pathlib import PureWindowsPath
import sqlite3
from maf11.storage import require as need


@contextmanager
def task_lock(path):
    need(path.resolve() == path, "unsafe_lock")
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        yield


def read(path):
    need(path.resolve(strict=True) == path, "unsafe_queue")
    return json.loads(path.read_bytes())


def safe_output(root, name):
    if not isinstance(name, str) or not name or ":" in name or "\\" in name:
        return False
    win = PureWindowsPath(name)
    if win.anchor or win.is_reserved() or any(
        p in ("", ".", "..") or p.startswith(".") or p.endswith((" ", "."))
        for p in name.split("/")
    ):
        return False
    candidate = root / name
    return candidate.resolve() == candidate and candidate.is_relative_to(root)

KEY=re.compile(r"[a-z][a-z0-9_-]{0,47}")
TERMINAL={"accepted","cancelled","failed","blocked","rejected","unverified","unknown"}

def permits_files(text,writable):
    return bool(writable and not re.search(r"(?i)\bread.only\b|без правок|не меняй|не редактируй",text) and
                not re.search(r"(?i)только (?:на )?чтение|без (?:записи|изменений)|не (?:трогай|пиши) файлы|do not (?:write|edit|modify)",text))

def key_of(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()

def fingerprint(spec):
    return key_of(json.dumps(spec,sort_keys=True,ensure_ascii=False,allow_nan=False))

def resolved(steps):
    """A later accepted read-only correction may satisfy a recorded failure."""
    fixed=set()
    for row in reversed(steps):
        if row["state"]!="accepted" and row["key"] not in fixed:return False
        if row.get("corrects"):fixed.add(row["corrects"])
    return bool(steps)

def atomic(path,row):
    need(path.resolve()==path,"unsafe_queue")
    with NamedTemporaryFile(dir=path.parent,delete=False) as file:
        tmp=Path(file.name)
        file.write(json.dumps(row,ensure_ascii=False,allow_nan=False).encode())
        file.flush()
        os.fsync(file.fileno())
    try:os.replace(tmp,path)
    finally:tmp.unlink(missing_ok=True)

class Board:
    _lock = staticmethod(task_lock)
    _write = staticmethod(atomic)
    _read = staticmethod(read)

    def __init__(self,root,owner,start,observe,*,authorize):
        self.authorize=authorize
        self.root,self.owner,self.start,self.observe=root,dict(owner),start,observe
        self.binding=self._identity()
        need(root.resolve()==root and all(str(UUID(owner[k]))==owner[k] for k in ("session_id","turn_id"))
             and re.fullmatch("[a-f0-9]{32}",owner["parent"]),"unsafe_parent")
        need(root.is_dir() and Path(owner["workspace"]).is_absolute(),"unsafe_workspace")
        self.file,self.lock=root/"board.json",root/"board.lock"
        with self._lock(self.lock):
            if not self.file.exists():
                self._write(self.file,dict(owner=self.binding,revision=owner["revision"],mode="running",steps=[]))
            state=self._load()
            need(state["revision"]<=owner["revision"],"stale_controller")
            if state["revision"]<owner["revision"]:
                state["revision"]=owner["revision"]
                if state["mode"]=="finished":state["mode"]="running"
                self._write(self.file,state)

    def _identity(self):
        return {k:self.owner[k] for k in ("parent","session_id","turn_id","workspace")}

    def _validate_detail(self,row,result):
        need(result and result["state"]=="accepted" and result["witness"]==row["witness"]
             and row["case"]==result["case"] and result.get("binding")==row["binding"]
             and isinstance(result.get("result"),str)
             and key_of(result["result"])==result.get("sha256")==row["sha256"],"unverified_result")

    def _validate_finish(self,state):
        need(state["mode"] in ("running","finished") and state["steps"],"no_active_steps")
        need(state["steps"][-1]["revision"]==state["revision"],"updated_instructions")
        need(resolved(state["steps"]),"unfinished_steps")
        for row in state["steps"]:
            if row["state"]=="accepted":self._detail(row)

    def _load(self):
        state=self._read(self.file)
        need(state["owner"]==self.binding,"foreign_controller")
        return state

    def _merge_observation(self,row,report):
        if row["state"]=="unknown" and (
            report["state"] not in TERMINAL-{"unknown"} or
            not re.fullmatch("[a-f0-9]{32}",report.get("case",""))
        ):
            return row
        return dict(row,**{k:v for k,v in report.items()
                           if k in {"case","state","witness","error","artifact","sha256"}})

    def _current(self):
        state=self._load()
        need(state["revision"]==self.owner["revision"],"stale_controller")
        changed=False
        for i,row in enumerate(state["steps"]):
            if row["state"] in TERMINAL-{"unknown"}:continue
            report=self.observe(row["key"])
            if report:
                if report.get("binding") != row["binding"]:
                    continue
                need(report["state"] in TERMINAL|{"running","reserved"},"invalid_state")
                if report["state"]=="accepted":
                    need(re.fullmatch("[a-f0-9]{32}",report.get("case","")) and
                         re.fullmatch("[a-f0-9]{64}",report.get("witness","")) and
                         isinstance(report.get("result"),str) and
                         key_of(report["result"]) == report.get("sha256"),"missing_review")
                updated=self._merge_observation(row,report)
                if updated!=row:
                    state["steps"][i]=updated
                    changed=True
        if changed:self._write(self.file,state)
        return state

    def status(self,key=None):
        with self._lock(self.lock):
            state=self._current()
            if key is None:
                return dict(parent=self.owner["parent"],revision=state["revision"],mode=state["mode"],steps=state["steps"])
            rows=[r for r in state["steps"] if r["key"]==key]
            need(len(rows)==1,"unknown_step")
            return self._detail(rows[0])

    def _detail(self,row):
        if row["state"]!="accepted":return dict(row)
        result=self.observe(row["key"])
        self._validate_detail(row,result)
        return dict(row,result=result["result"])

    def dispatch(self,key,task,check,*,after=(),outputs=(),profile="default",corrects=None):
        return self._dispatch(key,task,check,after,outputs,profile,corrects)

    def _admit(self,state,rows,idea,spec):
        need(not any(s["idea"]==idea for s in rows.values()),"duplicate_step")
        need(all(s["state"] in TERMINAL-{"unknown"} for s in rows.values()),"pending_or_unknown")

    def _reserve(self,state,row,spec):
        state["steps"].append(row)
        self._write(self.file,state)

    def _dispatch(self,key,task,check,after,outputs,profile,corrects,criteria=None,
                  *,independent=False,recovery_of=None):
        need(KEY.fullmatch(key) and key not in {"aux","con","nul","prn"},"invalid_step")
        need(not self.owner["protected"],"protected_parent")
        need(isinstance(profile,str) and KEY.fullmatch(profile),"invalid_profile_alias")
        need(task.strip() and check.strip() and len(task.encode())<=12000 and len(check.encode())<=3200,
             "bad_assignment")
        need(self.authorize(task,check,tuple(outputs),profile) is True,"assignment_not_authorized")
        need(not re.search(r"(?i)\bmaf(?:\.ps1)?\s+persist\b|/persistent\b|/goal\b",task+" "+check),"recursive_assignment")
        root=Path(self.binding["workspace"])
        need(not outputs or permits_files(task,self.owner["writable"]),"read_only_parent")
        need(len(outputs)<=16 and all(safe_output(root,f) for f in outputs),"invalid_output")
        need(len(set(after))==len(after)<=12 and all(KEY.fullmatch(dep) for dep in after),"bad_dependencies")
        spec=dict(**self.binding,key=key,task=task,check=check,after=list(after),outputs=list(outputs),profile=profile,corrects=corrects)
        if criteria is not None:
            spec["criteria"]=dict(criteria)
        if independent:spec["independent"]=True
        if recovery_of:spec["recovery_of"]=recovery_of
        signature=fingerprint(spec)
        idea=key_of(" ".join(task.casefold().split()))
        with self._lock(self.lock):
            state=self._current()
            rows={s["key"]:s for s in state["steps"]}
            if key in rows:
                need(rows[key]["signature"]==signature,"step_conflict")
                return self._detail(rows[key])
            need(state["mode"]=="running","controller_inactive")
            self._admit(state,rows,idea,spec)
            if corrects:
                old=rows.get(corrects)
                need(old and old["state"] in ("failed","rejected","unverified","blocked") and
                     not old["outputs"] and not outputs and old.get("case") and
                     not any(s.get("corrects")==corrects for s in rows.values()),"unsafe_correction")
                spec["problem"]=old.get("error","review_required")
            need(all(d in rows and rows[d]["state"]=="accepted" for d in after),"dependency_missing")
            inputs=[]
            for dep in after:
                detail=self._detail(rows[dep])
                inputs.append({"key":dep,"result":detail["result"],"witness":detail["witness"]})
            spec.update(revision=state["revision"],inputs=inputs,signature=signature)
            row=dict(key=key,idea=idea,goal=task[:250],check=check[:150],signature=signature,
                     binding=fingerprint(spec),state="reserved",revision=state["revision"],
                     after=list(after),outputs=list(outputs),profile=profile,corrects=corrects)
            if criteria is not None:
                row["covers"]=sorted(criteria)
            self._reserve(state,row,spec)
            try:self.start(spec)
            except Exception:
                row["state"]="unknown"
                self._write(self.file,state)
                raise
            return row

    def control(self,action):
        with self._lock(self.lock):
            state=self._current()
            need(state["mode"] not in {"finished","cancelled"},"closed")
            state["mode"]={"pause":"paused","resume":"running","cancel":"cancelled"}[action]
            self._write(self.file,state)
            return state["mode"]

    def finish(self):
        with self._lock(self.lock):
            state=self._current()
            self._validate_finish(state)
            state["mode"]="finished"
            self._write(self.file,state)
            return state["mode"]
