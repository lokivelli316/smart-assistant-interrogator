#!/usr/bin/env python3
"""Read-only, local MCP gateway; no device-control or provider-write dispatch."""
import datetime, hashlib, json, os, pathlib, queue, subprocess, sys, threading, urllib.request, urllib.error, uuid
ROOT=pathlib.Path(__file__).resolve().parent
HOME=pathlib.Path.home()
ALEXA=pathlib.Path(os.environ.get("SAI_ALEXA_DIR",str(HOME/"alexa-mcp"))).expanduser()
EXPORT=pathlib.Path(os.environ.get("SAI_EXPORT_DIR",str(HOME/".local/share/smart-assistant-interrogator/exports"))).expanduser()
GOOGLE="https://home.googleapis.com/mcp"
MAX=32*1024*1024
A_NAMES={"alexa_list_routines","alexa_get_routine"}
G_NAMES={"list_homes","list_automations"}
def pack(x): return json.dumps(x,ensure_ascii=False,indent=2,allow_nan=False)
def unwrap(r):
    if "error" in r: raise RuntimeError("Upstream RPC error: "+str(r["error"].get("code","unknown")))
    v=r["result"]
    if v.get("isError"): raise RuntimeError("Upstream tool reported failure; check local authentication")
    if "structuredContent" in v: return v["structuredContent"]
    c=v.get("content",[])
    if len(c)==1 and c[0].get("type")=="text": return json.loads(c[0]["text"])
    raise ValueError("Unexpected upstream result format; no completeness claim")
def message(i,m,p): return {"jsonrpc":"2.0","id":i,"method":m,"params":p}
class Alexa:
    def __enter__(self):
        env=dict(os.environ)
        env.pop("ALEXA_MCP_ALLOW_WRITE",None)
        env.pop("SAI_GOOGLE_ACCESS_TOKEN",None)
        env.update(ALEXA_MCP_AMAZON_PAGE="amazon.com",ALEXA_MCP_ACCEPT_LANGUAGE="en-US",ALEXA_MCP_PROXY_BIND="127.0.0.1",ALEXA_MCP_PROXY_IP="127.0.0.1")
        self.p=subprocess.Popen(["node",str(ALEXA/"dist/index.js")],cwd=ALEXA,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,encoding="utf-8")
        self.q=queue.Queue(maxsize=64); self.n=0
        def reader():
            for line in self.p.stdout:
                if len(line)>MAX: self.q.put(None); return
                try: self.q.put(json.loads(line))
                except ValueError: self.q.put(None); return
            self.q.put(None)
        threading.Thread(target=reader,daemon=True).start()
        try:
            self.rpc("initialize",{"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"smart-assistant-interrogator","version":"0.1.0"}})
            self.send({"jsonrpc":"2.0","method":"notifications/initialized"})
            return self
        except Exception: self.__exit__(None,None,None); raise
    def send(self,v):
        self.p.stdin.write(json.dumps(v)+"\n"); self.p.stdin.flush()
    def rpc(self,m,p):
        self.n+=1; self.send(message(self.n,m,p))
        for _ in range(64):
            r=self.q.get(timeout=60)
            if r is None: raise RuntimeError("Alexa MCP ended or returned invalid JSON")
            if r.get("id")==self.n:
                if "error" in r: raise RuntimeError("Alexa MCP RPC failed")
                return r
        raise RuntimeError("Alexa MCP response missing")
    def call(self,name,args):
        if name not in A_NAMES: raise PermissionError("Not a routine read")
        return unwrap(self.rpc("tools/call",{"name":name,"arguments":args}))
    def __exit__(self,*_):
        self.p.terminate()
        try: self.p.wait(timeout=5)
        except subprocess.TimeoutExpired: self.p.kill(); self.p.wait()
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*a,**k): return None
def google(name,args):
    if name not in G_NAMES: raise PermissionError("Not a routine read")
    # A user-authorized access token is provided by the local OAuth client, never by chat.
    token=os.environ.get("SAI_GOOGLE_ACCESS_TOKEN")
    if not token: raise RuntimeError("Google OAuth access token not configured locally; see docs/SETUP.md")
    req=urllib.request.Request(GOOGLE,data=json.dumps(message(1,"tools/call",{"name":name,"arguments":args})).encode(),headers={"Authorization":"Bearer "+token,"Content-Type":"application/json","Accept":"application/json, text/event-stream"},method="POST")
    try:
        with urllib.request.build_opener(NoRedirect).open(req,timeout=45) as resp:
            if resp.headers.get_content_type()=="text/event-stream":
                total=0; data=[]
                while True:
                    line=resp.readline(MAX+1); total+=len(line)
                    if total>MAX: raise ValueError("Google response exceeds cap")
                    if not line: break
                    if line.startswith(b"data:"): data.append(line[5:].lstrip().rstrip(b"\r\n"))
                    elif not line.strip() and data:
                        event=json.loads(b"\n".join(data)); data=[]
                        if event.get("id")==1: return unwrap(event)
                raise ValueError("No matching Google RPC response")
            b=resp.read(MAX+1)
            if len(b)>MAX: raise ValueError("Google response exceeds cap")
            return unwrap(json.loads(b))
    except urllib.error.HTTPError as e: raise RuntimeError("Google Home HTTP "+str(e.code)+"; check approval and local OAuth") from None
def google_pages(structure,pages=None):
    if pages is None: pages=[]
    seen=set(); token=None
    for _ in range(1000):
        args={"structureId":structure,"pageSize":100}
        if token: args["pageToken"]=token
        v=google("list_automations",args)
        if not isinstance(v,dict) or not isinstance(v.get("automations"),list): raise ValueError("Unexpected Google automation schema")
        pages.append(v); token=v.get("nextPageToken")
        if not token: return pages
        if token in seen: raise ValueError("Repeated Google page token")
        seen.add(token)
    raise ValueError("Google page cap reached")
def save(provider,raw,receipt):
    os.umask(0o077); EXPORT.mkdir(parents=True,exist_ok=True,mode=0o700)
    d=EXPORT/(provider+"-"+datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")+"-"+uuid.uuid4().hex[:10]); d.mkdir(mode=0o700)
    b=(pack(raw)+"\n").encode(); (d/"routines.json").write_bytes(b)
    receipt.update(provider=provider,created_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),sha256=hashlib.sha256(b).hexdigest(),source="provider MCP decoded JSON; exact string values, not transport bytes",historical_deleted_coverage="unknown")
    (d/"RECOVERY_RECEIPT.json").write_text(pack(receipt)+"\n",encoding="utf-8")
    (d/"VERBATIM.md").write_text("# "+provider+" routine archive\n\nExact decoded provider strings and original action structure are retained in JSON. No reconstructed text.\n\n"+"~~~json\n"+b.decode()+"~~~\n",encoding="utf-8")
    return {"directory":str(d),**receipt}
def export(provider,structure=None):
    if provider=="alexa":
        details=[]; failures=[]
        with Alexa() as a:
            rows=a.call("alexa_list_routines",{"limit":2000})
            if not isinstance(rows,list): raise ValueError("Unexpected Alexa list schema")
            for r in rows:
                rid=r.get("automationId") if isinstance(r,dict) else None
                if not isinstance(rid,str) or not rid: failures.append({"id":rid,"reason":"missing ID"}); continue
                try:
                    detail=a.call("alexa_get_routine",{"automationId":rid})
                    if not isinstance(detail,dict) or detail.get("automationId")!=rid: raise ValueError("Routine ID mismatch")
                    details.append(detail)
                except Exception as e: failures.append({"id":rid,"reason":type(e).__name__})
        return save(provider,{"list":rows,"details":details,"failures":failures},{"listed":len(rows),"recovered":len(details),"failed":len(failures),"coverage":"unverified-empty" if not rows else "partial" if failures or len(rows)>=2000 else "accessible-list-recovered; account completeness unverified"})
    if provider=="google":
        homes=google("list_homes",{})
        if not isinstance(homes,dict) or not isinstance(homes.get("structures"),list): raise ValueError("Unexpected Google home schema")
        ids=[h["structureId"] for h in homes["structures"] if h.get("structureId")]
        if structure:
            if structure not in ids: raise ValueError("Structure not in authorized home list")
            ids=[structure]
        pages={}; failures=[]
        for sid in ids:
            try:
                pages[sid]=[]
                google_pages(sid,pages[sid])
            except Exception as e: failures.append({"structureId":sid,"reason":type(e).__name__})
        n=sum(len(p["automations"]) for pp in pages.values() for p in pp)
        return save(provider,{"homes":homes,"pages":pages,"failures":failures},{"structures":len(ids),"recovered":n,"failed_structures":len(failures),"coverage":"partial" if failures else "unverified-empty" if not n else "accessible-home-automations; legacy personal routines unverified"})
    raise ValueError("Unknown provider")
def template(q=""):
    rows=json.loads((ROOT/"routines/smart-mouth.json").read_text(encoding="utf-8"))["routines"]
    return [r for r in rows if q.casefold() in (r["trigger"]+" "+r["response"]).casefold()]
def tool(name,description,properties=None,required=()):
    return {"name":name,"description":description,"inputSchema":{"type":"object","properties":properties or {},"required":list(required),"additionalProperties":False},"annotations":{"readOnlyHint":name!="export_routines","destructiveHint":False}}
S={"type":"string"}
TOOLS=[tool("status","Check local configuration, not live authentication"),tool("smart_mouth_library","Read original template responses, not live routines",{"query":S}),tool("alexa_list_routines","Read accessible Alexa routine summaries"),tool("alexa_get_routine","Read original Alexa routine detail",{"automationId":S},["automationId"]),tool("google_list_homes","List authorized Google homes"),tool("google_list_automations","Read all pages for an authorized Google home",{"structureId":S},["structureId"]),tool("export_routines","Write a new private local archive; never publish it",{"provider":{"type":"string","enum":["alexa","google"]},"structureId":S},["provider"])]
def dispatch(name,args):
    spec=next((x["inputSchema"] for x in TOOLS if x["name"]==name),None)
    if spec is None: raise PermissionError("Unknown or forbidden tool")
    if not isinstance(args,dict) or set(args)-set(spec["properties"]) or set(spec["required"])-set(args): raise ValueError("Invalid arguments")
    for k,v in args.items():
        if not isinstance(v,str) or len(v)>4096 or ("enum" in spec["properties"][k] and v not in spec["properties"][k]["enum"]): raise ValueError("Invalid argument")
    if name=="status": return {"alexa_built":(ALEXA/"dist/index.js").is_file(),"google_token_configured":bool(os.environ.get("SAI_GOOGLE_ACCESS_TOKEN")),"live_authentication":"not checked","export_dir":str(EXPORT),"write_provider_tools":False}
    if name=="smart_mouth_library": return {"source":"original supplied builder; template only","routines":template(args.get("query",""))}
    if name in A_NAMES:
        with Alexa() as a: return a.call(name,args if name.endswith("get_routine") else {"limit":2000})
    if name=="google_list_homes": return google("list_homes",{})
    if name=="google_list_automations": return google_pages(args["structureId"])
    if name=="export_routines": return export(args["provider"],args.get("structureId"))
def rpc(req):
    i=req.get("id"); m=req.get("method"); p=req.get("params") or {}
    if "id" not in req: return None
    if m=="initialize": v={"protocolVersion":"2025-03-26","capabilities":{"tools":{}},"serverInfo":{"name":"smart-assistant-interrogator","version":"0.1.0"}}
    elif m=="ping": v={}
    elif m=="tools/list": v={"tools":TOOLS}
    elif m=="tools/call":
        try: v={"content":[{"type":"text","text":pack(dispatch(p["name"],p.get("arguments",{})))}]}
        except Exception as e: v={"isError":True,"content":[{"type":"text","text":str(e) if isinstance(e,(RuntimeError,PermissionError,ValueError)) else type(e).__name__}]}
    else: return {"jsonrpc":"2.0","id":i,"error":{"code":-32601,"message":"Method not found"}}
    return {"jsonrpc":"2.0","id":i,"result":v}
if __name__=="__main__":
    if len(sys.argv)>1:
        import argparse
        parser=argparse.ArgumentParser(description="Local routine interrogation; never writes to providers")
        sub=parser.add_subparsers(dest="command",required=True)
        sub.add_parser("status")
        lib=sub.add_parser("library"); lib.add_argument("--query",default="")
        exp=sub.add_parser("export"); exp.add_argument("provider",choices=["alexa","google"]); exp.add_argument("--structure-id")
        a=parser.parse_args()
        try:
            if a.command=="status": result=dispatch("status",{})
            elif a.command=="library": result=dispatch("smart_mouth_library",{"query":a.query})
            else:
                args={"provider":a.provider}
                if a.structure_id: args["structureId"]=a.structure_id
                result=dispatch("export_routines",args)
            print(pack(result))
        except Exception as e:
            print("FAILED: "+(str(e) if isinstance(e,(RuntimeError,PermissionError,ValueError)) else type(e).__name__),file=sys.stderr); sys.exit(1)
        sys.exit(0)
    for line in sys.stdin:
        try:
            r=rpc(json.loads(line))
            if r is not None: print(json.dumps(r,ensure_ascii=False),flush=True)
        except Exception: print(json.dumps({"jsonrpc":"2.0","id":None,"error":{"code":-32600,"message":"Invalid request"}}),flush=True)
