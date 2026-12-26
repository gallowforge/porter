#!/usr/bin/env python3
"""Every prefix of an installer, byte by byte, piped into bash as 'curl -L ... | bash' does. Runs only inside the sandbox.
Each run gets its own empty home, which is also its working directory, so no run can see what another left behind.
usage: cuts.py <script> <linux|mac> <fresh|upgrade> <cpu> <out.json>
fresh:   empty home. upgrade: an older Porter (CLI, runtime, exec mixin) is already in ~/.porter.
On the PC the defaults hold (sandbox paths). On a GitHub runner the workflow sets WORK, MOCK_DIR, SYSPATH and SHELL_BIN."""
import sys,os,subprocess,tempfile,shutil,json,collections,stat,concurrent.futures as f
assert os.environ.get("INBOX")=="1"
script,osname,mode,cpu,outjson=sys.argv[1:6]; src=open(script,"rb").read()
WORK=os.environ.get("WORK","/w"); MOCK=os.environ.get("MOCK_DIR","/mock"); SYSPATH=os.environ.get("SYSPATH","/usr/bin"); SHELL=os.environ.get("SHELL_BIN","bash")
FILES=(("cli","porter"),("runtime","runtimes/porter-runtime"),("mixin","mixins/exec/exec"))
def seed(p):
    for _,rel in FILES:
        os.makedirs(os.path.dirname(p+"/"+rel),exist_ok=True); open(p+"/"+rel,"w").write("#!/bin/bash\necho old\n"); os.chmod(p+"/"+rel,0o755)
def look(p):
    d={}
    for name,rel in FILES:
        q=p+"/"+rel
        if not os.path.exists(q): d[name]="missing"; continue
        body=open(q,errors="replace").read(); x=bool(os.stat(q).st_mode & stat.S_IXUSR)
        d[name]=("old" if body=="#!/bin/bash\necho old\n" else "new")+("" if x else ", not executable")
    left=[]
    for dp,_,fs in os.walk(p):
        left+=[os.path.relpath(dp+"/"+x,p) for x in fs if x.startswith(".porter")]
    return d,sorted(left)
def state(d,left):
    v=[d[n] for n,_ in FILES]
    if v==["new"]*3: s="installed"
    elif all(x=="missing" for x in v): s="nothing installed"
    elif v==["old"]*3: s="old Porter untouched"
    else: s="half installed"
    return s+(", temporary files left" if left else "")
def one(n):
    h=tempfile.mkdtemp(dir=WORK); os.mkdir(h+"/tmp"); p=h+"/.porter"
    if mode=="upgrade": seed(p)
    env={"HOME":h,"PATH":MOCK+":"+SYSPATH,"TERM":"dumb","TMPDIR":h+"/tmp","MOCK_LOG":h+"/calls.log","MOCK_OS":osname,"MOCK_CPU":cpu}
    try:
        try:
            r=subprocess.run([SHELL],input=src[:n],capture_output=True,timeout=20,env=env,cwd=h); rc=r.returncode; out=(r.stdout+r.stderr)[-400:].decode("utf-8","replace")
        except subprocess.TimeoutExpired: rc=-999; out="TIMEOUT"
        d,left=look(p); calls=open(h+"/calls.log").read().splitlines() if os.path.exists(h+"/calls.log") else []
        return {"n":n,"exit":rc,"state":state(d,left),"files":d,"left":left,"calls":calls,"out":out.replace(os.path.realpath(h),"H").replace(h,"H")}
    finally: shutil.rmtree(h,ignore_errors=True)
with f.ThreadPoolExecutor(8) as x: R=list(x.map(one,range(1,len(src)+1)))
json.dump(R,open(outjson,"w"),indent=0)
c=collections.Counter((("exit 0" if r["exit"]==0 else "error"),r["state"]) for r in R[:-1])
print(f"{script} os={osname} cpu={cpu} mode={mode}: {len(src)} bytes; {len(R)-1} cuts")
for k,v in sorted(c.items()): print(f"  {v:5} {k[0]:7} {k[1]}")
# what exactly is on disk in the half-installed cases that exit 0
h=collections.Counter(json.dumps(r["files"],sort_keys=True) for r in R[:-1] if r["exit"]==0 and r["state"].startswith("half"))
for k,v in sorted(h.items(),key=lambda kv:-kv[1]): print(f"        exit 0, half installed x{v}: {k}")
print("  whole script: exit",R[-1]["exit"],R[-1]["state"],R[-1]["files"])
