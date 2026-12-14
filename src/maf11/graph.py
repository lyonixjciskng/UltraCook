"""Bounded fan-out, independent branch scoring, targeted repair, then lead handoff."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
import re
import time

from .criteria import acceptance_checks

ROLES={
    "sources": "Привяжи каждый существенный факт к источнику и точной строке либо фрагменту. Отдели отсутствующие данные.",
    "logic": "Независимо реши задачу, проверь расчёты, противоречия и границы выводов.",
    "structure": "Собери пригодный к использованию черновик по условиям и требуемому формату.",
    "implementation": "Дай конкретное решение с учётом зависимостей и контрактов, при наличии исходников предложи точечный патч.",
    "test": "Подбери и разберись с граничными и ошибочными сценариями, назови ожидаемый и наблюдаемый результаты отдельно.",
    "visual": "Проверь композицию, информационную иерархию и сценарии по доступным данным. Не утверждай, что видел недоступные изображения.",
    "quality": "Проверь ветки по отдельности. Оцени только порученную роль. Для каждой ошибки укажи ровно ответственного и конкретную правку.",
}
SIZE={"solo":1,"pair":2,"trio":3,"quad":4}
MODELS={"sol_medium":("gpt-6.2-sol","medium"),"sol_high":("gpt-6.2-sol","high"),
        "sol_max":("gpt-6.2-sol","max"),"astra_high":("gpt-6.3-astra","high"),"astra_max":("gpt-6.3-astra","max")}
PROBLEMS=("none","missing","mismatch","unsupported","invalid","unsafe","blocked")

def diagnose(records):
    """One testable hypothesis; missing observation is not a quality score."""
    missing=next((r for r in records if r["outcome"]!="returned"),None)
    if missing:
        return dict(role=missing["role"],cause="unconfirmed_operation",error=missing.get("error"),improvement=None,
                    experiment="Сверить журнал выдачи, исключить повтор незавершённой операции.")
    limited=next((r for r in records if r.get("coverage")=="structure_only"),None)
    if limited:
        return dict(role=limited["role"],cause="restricted_evidence",improvement=None,
                    experiment="Оставить проверку содержимого ведущему в исходном контуре.")
    scores=[r for r in records if "score" in r]
    if not scores:return None
    weak=min(scores,key=lambda r:r["score"])
    last=next(r for r in reversed(scores) if r["role"]==weak["role"])
    ideas={"missing":"Добавить проверку комплектности перед выдачей.",
           "mismatch":"Сверить значения повторным расчётом.",
           "unsupported":"Сопоставить каждый тезис с источником.",
           "invalid":"Проверить структуру до передачи.",
           "none":"Сопоставить тот же результат с менее затратным профилем."}
    return dict(role=weak["role"],cause=weak["issue"],before=weak["score"],after=last["score"],
                improvement=last["score"]-weak["score"],experiment=ideas.get(weak["issue"],"Проверить допуск."))
def obj(**fields):
    return {"type":"object","properties":fields,"required":list(fields),"additionalProperties":False}

STRING={"type":"string"}
REPORT=obj(finding=STRING,evidence={"type":"array","items":STRING},limits=STRING)
CHECK=obj(scores={"type":"array","items":obj(role=STRING,score={"type":"integer"},
           issue={"type":"string","enum":list(PROBLEMS)},fix=STRING)})

def offers(spec):
    text=spec["text"].casefold()
    if spec.get("protected") or re.search(r"без (?:помощников|агентов|субагентов|инструментов)|не (?:запускай|используй|привлекай) (?:никаких |других )?(?:агент|помощник|исполнител|субагент)|только (?:этот чат|локально)|no (?:agents|tools)",text):
        return []
    explicit=spec.get("parallel") or re.search(r"\bswarm\b|(?:mega|giga|ultra)[ -]+cook|\bultracook\b|ультра[ -]+кук|параллельн|командой агент|независимыми агент|запусти (?:несколько|двух) агент",text)
    if explicit:
        return ["pair","trio","quad"]
    flags=set(spec["flags"])
    split=spec.get("planner")=="split" or bool(flags & {"multiple","long"}) or (
        "compare" in flags and "compute" not in flags) or (
        spec["kind"]=="implementation" and "validate" in flags) or (
        spec["domain"] in {"research","citations"} and (len(text)>150 or spec.get("sources")))
    if not split or (len(text)<56 and not spec["sources"]):
        return []
    return ["solo","pair","trio"] + (["quad"] if "multiple" in flags else [])

def roles(spec):
    domain=spec["domain"]
    preferred=[]
    if spec["sources"] or domain in {"research","citations"}:preferred+=["sources"]
    if domain in {"ui","image","geometry","media","slides"}:preferred+=["visual"]
    if domain in {"code","ui","debug"} or spec["kind"]=="implementation":preferred+=["implementation","test"]
    return list(dict.fromkeys(preferred+["logic","structure","test","sources"]))

def parse(text,role,expected):
    if not isinstance(text,str) or len(text.encode())>16000:raise ValueError("size")
    answer=json.loads(text)
    if role!="quality":
        if (set(answer)!={"finding","evidence","limits"} or not isinstance(answer["finding"],str)
                or not answer["finding"].strip() or not isinstance(answer["limits"],str)
                or not isinstance(answer["evidence"],list) or not all(isinstance(s,str) for s in answer["evidence"])):
            raise ValueError("wrong_report")
        return answer
    items=answer["scores"]
    if not isinstance(items,list) or len(items)!=len(expected) or {i["role"] for i in items}!=set(expected):
        raise ValueError("unscored_branch")
    for row in items:
        if (type(row["score"])!=int or not 0<=row["score"]<=100 or row["issue"] not in PROBLEMS
                or not isinstance(row["fix"],str) or (row["issue"]!="none" and not row["fix"].strip())):
            raise ValueError("invalid_score")
        if row["score"]<70 and row["issue"]=="none":
            raise ValueError("unexplained_defect")
    return items

def _repair_options(problem, node, records, fixes, can_add):
    if problem["issue"] in {"blocked", "unsafe"}:
        return ["lead"]
    prior = next((r for r in reversed(records) if r["role"] == node["role"]
                  and r["round"] < node["round"] and r["outcome"] == "returned"), None)
    if prior and node["output"] == prior["output"] and any(
        f["owner"] == prior["key"] and f["issue"] == problem["issue"]
        and f["fix"].split() == problem["fix"].split() for f in fixes
    ):
        return ["replace", "lead"]
    return ["repair", "replace"] + (["add"] if can_add else []) + ["lead"]


def _can_share(policy, role, fix, previous):
    """The host approves the exact correction payload for its recipient."""
    if not callable(policy):
        return policy is True
    try:
        text = json.dumps(dict(fix=fix, previous=previous), ensure_ascii=False)
        return policy(role, text) is True
    except Exception:
        return False


def execute(spec, select, invoke, *, extract_checks=True):
    choices=offers(spec)
    if choices and extract_checks:
        spec = dict(spec, checks=acceptance_checks(spec["text"], spec.get("checks", ())))
    transfer = spec.get("allow_previous", True)
    votes=[]
    records=[]
    edges=[]
    width=1
    def pick(name,axis,options,role="lead",stage="plan",issue="none",default=None):
        features={k:spec[k] for k in ("kind","domain","flags")}
        features.update(role=role,stage=stage,size=width,issue=issue)
        vote=select(name,axis,features,options.copy(),default or options[0])
        if vote["choice"] not in options:raise ValueError("unavailable_choice")
        votes.append(dict(vote,key=name,axis=axis,role=role,stage=stage,issue=issue))
        return vote["choice"]
    formation=pick("formation","formation",choices,default="pair") if choices else "solo"
    width=SIZE[formation]
    if width==1:return dict(mode="solo",state="solo",votes=votes,records=[],edges=[],overlap=False,branches={})
    ultra=bool(re.search(r"(?i)\bultracook\b|\bultra[ -]+cook|ультра[ -]+кук",spec["text"]))
    pool=roles(spec)
    assigned=[]
    for i in range(width):
        # Distinct specialists own disjoint report slots.
        candidates=["test"] if ultra and i==width-1 and "test" in pool else pool[:min(3,len(pool))]
        focus=pick(f"focus_{i}","focus",candidates) if len(candidates)>1 else candidates[0]
        pool.remove(focus)
        assigned.append(focus)

    def assignment(role,round_no,*,prior=None,change=False):
        key=f"{role}_{round_no}"
        models=list(MODELS)
        if change and prior:models.remove(prior["profile"])
        if role=="quality":
            models=["sol_high","sol_medium"]
        default="sol_high" if role in {"quality","logic","implementation"} else "sol_medium"
        stage="check" if role=="quality" else ("revise" if round_no else "dispatch")
        profile=pick(key+"_model","assignment",models,role,stage,default=default if default in models else models[0])
        contexts=["task","checks"]
        if spec["sources"]:contexts.insert(0,"sources")
        if prior:contexts.insert(0,"previous")
        context="checks" if role=="quality" else pick(key+"_material","context",contexts,role,stage)
        tools=["crosscheck"]
        if spec["sources"]:tools.insert(0,"reader")
        if spec.get("calculations"):tools.insert(0,"calculation")
        if prior:tools.insert(0,"diff")
        tool=pick(key+"_tool","tool",tools,role,stage) if len(tools)>1 else tools[0]
        skills=spec.get("skills",{}).get(role,[])
        skill=pick(key+"_skill","skill",[*skills,"general"],role,stage) if skills else "general"
        model,effort=MODELS[profile]
        return dict(key=key,role=role,round=round_no,model=model,effort=effort,profile=profile,context=context,tool=tool,skill_alias=skill)

    def launch(node,branches=None,fix="",previous=None):
        packet={"goal":spec["text"],"mission":ROLES[node["role"]],"checks":spec["checks"],
                "focus":node["context"],"method":node["tool"]}
        if spec.get("local_index"):packet["source_coverage"]=spec["local_index"]
        if spec["sources"] and (node["context"]=="sources" or node["tool"]=="reader" or node["role"] in ("sources","quality")):
            packet["sources"]=spec["sources"]
        if spec.get("calculations") and (node["tool"]=="calculation" or node["role"]=="quality"):
            packet["calculations"]=spec["calculations"]
        if fix:packet.update(fix=fix,previous=previous)
        if branches:packet["branches"]=branches
        start=time.perf_counter_ns()
        try:
            # A callback cannot modify the stored finding or the next role's input.
            raw=invoke(node.copy(),deepcopy(packet),deepcopy(CHECK if branches else REPORT))
            if raw.get("status")!="returned":raise ValueError("unresolved")
            output=parse(raw["text"],node["role"],branches)
            return dict(node,started=start,ended=time.perf_counter_ns(),outcome="returned",output=output,
                        **{k:raw.get(k) for k in ("thread","turn","archived","skill","evidence","started_ns","ended_ns","held","delivery","usage_tokens","startup_ns")})
        except Exception as exc:
            # A failed or uncertain provider operation is never sent twice.
            return dict(node,started=start,ended=time.perf_counter_ns(),outcome="unconfirmed",error=type(exc).__name__)

    with ThreadPoolExecutor(max_workers=width) as executor:
        nodes=list(executor.map(lambda role:assignment(role,0),assigned))
        first=list(executor.map(launch,nodes))
    records.extend(first)
    for node in first:edges.append(["lead",node["key"],"scope"])
    def overlap(a,b):
        if a["outcome"]!="returned" or b["outcome"]!="returned":return False
        return max(n.get("started_ns") or n["started"] for n in (a,b))<min(n.get("ended_ns") or n["ended"] for n in (a,b))
    concur=any(overlap(a,b) for i,a in enumerate(first) for b in first[i+1:])
    latest={node["role"]:node for node in first}
    fixes=[]
    escalated=set()
    state="needs_lead"
    next_step="escalate"
    extra_check=False
    for round_no in range(3):
        if any(node["outcome"]!="returned" for node in latest.values()):break
        for node in latest.values():
            if node.get("held"):
                escalated.add(node["role"])
                node.update(coverage="structure_only", issue="held")
        if escalated:break
        branches={role:node["output"] for role,node in latest.items()}
        judge=launch(assignment("quality",round_no),branches)
        records.append(judge)
        edges.extend([n["key"],judge["key"],"finding"] for n in latest.values())
        if judge["outcome"]!="returned":break
        problems=[]
        for rating in judge["output"]:
            node=latest[rating["role"]]
            if rating["role"] in (judge.get("held") or []):
                escalated.add(rating["role"])
                node.update(coverage="structure_only",issue="held")
                continue
            node["coverage"]="content"
            node.update(score=rating["score"],issue=rating["issue"])
            if rating["issue"]!="none":problems.append(rating)
        if escalated:break
        if not problems:
            options=["join","escalate"]
            if not extra_check and round_no<2 and min(row["score"] for row in judge["output"])<90:
                options.insert(1,"inspect")
            next_step=pick("progress_"+str(round_no),"progress",options,"quality","check")
            if next_step=="inspect":
                extra_check=True
                weak=min(judge["output"],key=lambda row:row["score"])["role"]
                problems=[dict(role=weak,issue="unsupported",fix="Перепроверь самое слабое допущение и приведи подтверждение или границу.")]
            else:
                state="ready" if next_step=="join" else "needs_lead"
                break
        if round_no==2:break
        changed=False
        for defect in problems:
            role=defect["role"]
            original=latest[role]
            options = _repair_options(defect, original, records, fixes, bool(pool and len(latest)<4))
            if options != ["lead"] and not _can_share(transfer, role, defect["fix"], original["output"]):
                action = "lead"
            else:
                action=pick(original["key"]+"_repair","recovery",options,role,"revise",defect["issue"])
            fixes.append(dict(defect,action=action,owner=original["key"]))
            if action=="lead":
                escalated.add(role)
                break
            previous=original["output"]
            if action=="add":
                extra=pick(original["key"]+"_extra","focus",pool,role,"revise",defect["issue"])
                if not _can_share(transfer, extra, defect["fix"], previous):
                    fixes[-1]["action"]="lead"
                    escalated.add(role)
                    break
                pool.remove(extra)
                add=assignment(extra,round_no+1)
                latest[extra]=launch(add,fix=defect["fix"],previous=previous)
                records.append(latest[extra])
                edges.append([judge["key"],add["key"],"support"])
                if latest[extra]["outcome"]!="returned":break
                if latest[extra].get("held"):
                    escalated.add(extra)
                    latest[extra].update(coverage="structure_only", issue="held")
                    break
                previous=[previous,latest[extra]["output"]]
                if not _can_share(transfer, role, defect["fix"], previous):
                    escalated.add(role)
                    break
            node=assignment(role,round_no+1,prior=original,change=action=="replace")
            latest[role]=launch(node,fix=defect["fix"],previous=previous)
            records.append(latest[role])
            edges.append([judge["key"],node["key"],"specific_fix"])
            if latest[role]["outcome"]!="returned":break
            changed=True
        if escalated or not changed:break
    if escalated or state!="ready":next_step="escalate"
    edges.append([records[-1]["key"],"lead","integration"])
    return dict(mode="team",state=state,votes=votes,records=records,edges=edges,overlap=concur,
                local_index=spec.get("local_index",[]),diagnosis=diagnose(records),escalated=sorted(escalated),
                formation=formation,repairs=fixes,ultra=ultra,next=next_step,
                branches={role:n.get("output") for role,n in latest.items()})
