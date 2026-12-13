import json
import threading
import time
import unittest

from maf11 import graph

class Workflow(unittest.TestCase):
    def setUp(self):
        self.spec=dict(text="Сравни две даты и объясни разницу",kind="review",domain="analysis",
                       flags=["compare"],sources={"record.md":"1. Installed Monday"},checks=["date"],parallel=True)
        self.calls=[]
        self.hits=[]
    def select(self,name,axis,features,options,default):
        self.calls.append((name,axis,features,options))
        return {"choice":options[0],"origin":"fixture"}
    def job(self, node, packet, schema):
        self.hits.append(node['role'])
        if node['role']=='quality':
            value={"scores":[{"role":role,"score":95,"issue":"none","fix":""} for role in packet["branches"]]}
        else:
            value={"finding":node["role"]+" answer","evidence":["line 1"],"limits":"none"}
        return dict(text=json.dumps(value),status="returned",thread=node['key'],turn=node['key']+"-t",archived=True)
    def test_solo_no_dispatch(self):
        for spec in (dict(self.spec,protected=True),dict(self.spec,text="Ответь без агентов",parallel=False),
                     dict(self.spec,text="сколько будет 2+3?",domain="arithmetic",flags=[],parallel=False,sources={})):
            result=graph.execute(spec,self.select,self.job)
            self.assertEqual(result["mode"],"solo")
        self.assertFalse(self.hits)
        self.assertFalse(self.calls)
    def test_two_independent_branches_and_one_merge(self):
        barrier=threading.Barrier(2,timeout=2)
        def run(node, data,schema):
            if node["role"]!="quality":barrier.wait()
            else:self.assertEqual(len(data["branches"]),2)
            return self.job(node,data,schema)
        result=graph.execute(self.spec,self.select,run)
        self.assertEqual(result['mode'],'team')
        self.assertEqual(result['state'],'ready')
        self.assertTrue(result['overlap'])
        self.assertEqual(len(set(self.hits)),3)
        self.assertEqual(self.hits[-1],'quality')
    def test_targeted_retry_no_repeat_of_other_role(self):
        old=None
        def run(node,data,schema):
            nonlocal old
            result=self.job(node,data,schema)
            if node['role']=='quality' and old is None:
                value=json.loads(result["text"])
                bad=value['scores'][0]
                old=bad["role"]
                bad.update(score=45,issue="missing",fix="add the overlooked date")
                result["text"]=json.dumps(value)
            elif node['role']!='quality' and old:
                self.assertEqual(node['role'],old)
                self.assertIn("overlooked",data["fix"])
            return result
        result=graph.execute(self.spec,self.select,run)
        self.assertEqual(result["state"],"ready")
        self.assertEqual(self.hits.count(old),2)
        self.assertEqual(self.hits.count("quality"),2)
        self.assertEqual(len(self.hits),5)
    def test_timeout_does_not_repeat_unknown_work(self):
        def run(node,data,schema):
            if node["role"]=="sources":
                self.hits.append("sources")
                raise TimeoutError()
            return self.job(node,data,schema)
        result=graph.execute(self.spec,self.select,run)
        self.assertEqual(self.hits.count("sources"),1)
        self.assertNotEqual(result["state"],"ready")
    def test_malformed_quality_is_not_approval(self):
        def run(node,data,schema):
            if node["role"]=="quality":return {"status":"returned","text":'{"scores":[]}'}
            return self.job(node,data,schema)
        result=graph.execute(self.spec,self.select,run)
        self.assertNotEqual(result["state"],"ready")
    def test_aggregate_does_not_know_private_inputs(self):
        graph.execute(self.spec,self.select,self.job)
        self.assertNotIn("record.md",str(self.calls))
        self.assertNotIn("Monday",str(self.calls))
        self.assertNotIn("Сравни",str(self.calls))

    def test_ultra_cookin_requires_parallel_and_an_extra_edge_case(self):
        def vote(name,axis,f,options,default):
            return self.select(name,axis,f,options,default)
        result=graph.execute(dict(self.spec,parallel=False,text="Ultra cookin!"),vote,self.job)
        self.assertTrue(result.get("ultra"))
        self.assertGreaterEqual(len(result["branches"]),2)
        self.assertIn("test",result["branches"])
        self.assertTrue(any(axis=="progress" for _,axis,_,_ in self.calls))
        checks=[row for row in result["records"] if row["role"]=="quality"]
        self.assertTrue(checks and all(r["profile"].startswith("sol_") for r in checks))

    def test_no_review_loop_when_all_work_is_done(self):
        result=graph.execute(self.spec,self.select,self.job)
        self.assertEqual(self.hits.count("quality"),1)
        self.assertEqual(result.get("next"),"join")

    def test_assignment_to_lead_is_sticky(self):
        def run(node,data,schema):
            reply=self.job(node,data,schema)
            if node["key"]=="quality_0":
                report=json.loads(reply["text"])
                report["scores"][0].update(score=40,issue="blocked",fix="ask lead")
                report["scores"][1].update(score=45,issue="missing",fix="missing one date")
                reply["text"]=json.dumps(report)
            return reply
        out=graph.execute(self.spec,self.select,run)
        self.assertEqual(out["state"],"needs_lead")
        self.assertEqual(out["next"],"escalate")
        self.assertIn("sources",out["escalated"])

    def test_add_and_recheck_only_failed_role(self):
        def select(name,axis,f,options,default):
            return {"choice":"add"} if axis=="recovery" else self.select(name,axis,f,options,default)
        def run(node,data,schema):
            reply=self.job(node,data,schema)
            if node["key"]=="quality_0":
                report=json.loads(reply["text"])
                report["scores"][0].update(score=50,issue="missing",fix="find evidence")
                reply["text"]=json.dumps(report)
            return reply
        out=graph.execute(self.spec,select,run)
        self.assertEqual(len(out["branches"]),3)
        self.assertEqual(self.hits.count("logic"),1)
        self.assertEqual(out["state"],"ready")

    def test_role_uses_selected_skill_and_source_priority(self):
        picked=[]
        def run(node,data,schema):
            if node["role"]=="sources":
                picked.append(node.get("skill_alias"))
            return self.job(node,data,schema)
        graph.execute(dict(self.spec,skills={"sources":["search_first"]}),self.select,run)
        self.assertEqual(picked,["search_first"])

    def test_replacement_records_changed_worker_only(self):
        def select(name,axis,f,options,default):
            return {"choice":"replace"} if axis=="recovery" else self.select(name,axis,f,options,default)
        def run(node,data,schema):
            reply=self.job(node,data,schema)
            if node["key"]=="quality_0":
                report=json.loads(reply["text"])
                report["scores"][0].update(score=50,issue="missing",fix="recover a date")
                reply["text"]=json.dumps(report)
            return reply
        out=graph.execute(self.spec,select,run)
        versions=[r for r in out["records"] if r["role"]=="sources"]
        self.assertEqual(len(versions),2)
        self.assertNotEqual(versions[0]["model"]+versions[0]["effort"],versions[1]["model"]+versions[1]["effort"])
        self.assertEqual(out["diagnosis"]["role"],"sources")
        self.assertEqual(out["diagnosis"]["improvement"],45)
        self.assertEqual(out["state"],"ready")

if __name__=="__main__":unittest.main()
