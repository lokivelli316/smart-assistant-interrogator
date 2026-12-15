import unittest, tempfile, pathlib, json, hashlib
from unittest.mock import patch
import server
class Test(unittest.TestCase):
    def test_library(self):
        a=server.template(); self.assertEqual(len(a),40); self.assertEqual(len({x["id"] for x in a}),40)
        self.assertEqual(a[0]["trigger"],"well that sucks")
    def test_forbidden(self):
        for n in ["alexa_delete_routine","run_home_actions","save_automation"]:
            with self.assertRaises(PermissionError): server.dispatch(n,{})
    def test_args(self):
        with self.assertRaises(ValueError): server.dispatch("status",{"bad":"yes"})
    def test_google_pagination(self):
        with patch.object(server,"google",side_effect=[{"automations":[{"name":"a"}],"nextPageToken":"x"},{"automations":[{"name":"b"}]}]) as g:
            self.assertEqual(len(server.google_pages("h")),2); self.assertEqual(g.call_args_list[1].args[1]["pageToken"],"x")
    def test_google_loop(self):
        with patch.object(server,"google",return_value={"automations":[],"nextPageToken":"x"}):
            with self.assertRaises(ValueError): server.google_pages("h")
    def test_partial_pages(self):
        pages=[]
        with patch.object(server,"google",side_effect=[{"automations":[{"name":"a"}],"nextPageToken":"x"},RuntimeError("provider unavailable")]):
            with self.assertRaises(RuntimeError): server.google_pages("h",pages)
        self.assertEqual(len(pages),1)
    def test_receipt(self):
        with tempfile.TemporaryDirectory() as t,patch.object(server,"EXPORT",pathlib.Path(t)):
            payload={"response":"abso-fucking-lutely\n  EXACT"}
            r=server.save("test",payload,{"coverage":"fixture"})
            b=(pathlib.Path(r["directory"])/"routines.json").read_bytes()
            self.assertEqual(json.loads(b),payload); self.assertEqual(hashlib.sha256(b).hexdigest(),r["sha256"])
    def test_unwrap(self):
        self.assertEqual(server.unwrap({"result":{"content":[{"type":"text","text":"[]"}]}}),[])
        with self.assertRaises(RuntimeError): server.unwrap({"result":{"isError":True}})
    def test_rpc(self):
        r=server.rpc({"id":1,"method":"tools/list"}); self.assertEqual(len(r["result"]["tools"]),7)
if __name__=="__main__": unittest.main()
