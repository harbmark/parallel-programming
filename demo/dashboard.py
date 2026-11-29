#!/usr/bin/env python3
"""Live demo dashboard: one command, everything in the browser.

    ./demo.sh                      (same as: python3 demo/dashboard.py)

Then open http://localhost:8000 in the laptop's browser (VirtualBox NAT port
forwarding 8000 -> 8000 on the launching VM; see README, "Live demo").

What it does, all from the page:
  * Check the cluster: where MPI places the ranks, and a Tailscale ping to
    every other VM (direct or DERP, round-trip time).
  * Run Cases 1 and 2 across the VMs with ./heat --decomp strips|blocks, run
    the serial program with the same options, compare the two output files
    bit for bit, and show both heat maps and the timings (t_comp, t_comm,
    communication share).
  * Change N, P, the decomposition or the step count on request, with a time
    estimate before each run and a guard against runs too long for the demo.

Python standard library only (no numpy or matplotlib needed): the heat maps
are drawn in the browser from the output files.

Options:
  --port 8000              port to serve on
  --hostfile docs/hosts_safe
  --local                  rehearse on one machine (no hostfile, no Tailscale)
"""
import argparse
import array
import filecmp
import json
import math
import os
import re
import socket
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = "/tmp/demo"
R = 0.2
MAX_SECONDS = 150          # runs estimated longer than this need "run anyway"
STARTUP_S = 4.0            # per mpirun launch across the VMs (measured: a few s)

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("--port", type=int, default=8000)
ap.add_argument("--hostfile", default="docs/hosts_safe")
ap.add_argument("--local", action="store_true", help="one machine, for rehearsal")
args = ap.parse_args()

os.chdir(ROOT)
os.makedirs(OUT, exist_ok=True)


def hosts_from_file(path):
    hosts, slots = [], 0
    try:
        for line in open(path):
            line = line.split("#")[0].split()
            if not line:
                continue
            n = 1
            for tok in line[1:]:
                if tok.startswith("slots="):
                    n = int(tok.split("=")[1])
            hosts.append(line[0])
            slots += n
    except OSError:
        pass
    return hosts, slots


HOSTS, SLOTS = ([], os.cpu_count() or 4) if args.local else hosts_from_file(args.hostfile)


def mpirun_prefix(p):
    if args.local:
        return ["mpirun", "--oversubscribe", "-np", str(p)]
    return ["mpirun", "--hostfile", args.hostfile, "-np", str(p), "--map-by", "node",
            "--mca", "btl", "tcp,self",
            "--mca", "btl_tcp_if_include", "tailscale0",
            "--mca", "oob_tcp_if_include", "tailscale0"]


def parse_kv(line):
    return {k: v for k, v in re.findall(r"(\w+)=(\S+)", line)}


# ---------------------------------------------------------------- context data
def context():
    """Measured facts from the repository, shown beside the live runs."""
    links, membw = [], []
    try:
        import csv
        for row in csv.DictReader(open("part0/results/network_summary.csv")):
            if row["routing"] != "local":
                a, b = row["configuration"].split("_")
                links.append({"link": f"{a} – {b}",
                              "ts_ms": round(float(row["ts_us"]) / 1000, 1),
                              "mbps": round(float(row["bandwidth_MBps"]), 2)})
    except (OSError, KeyError, ValueError):
        pass
    for name in ("mark", "matheos", "maroun"):
        best = None
        try:
            for line in open(f"part0/results/membw_{name}.log"):
                m = re.search(r"threads=1 copy_GBs=([\d.]+)", line)
                if m:
                    best = max(best or 0, float(m.group(1)))
        except OSError:
            pass
        if best:
            membw.append({"vm": name, "gbs": best})
    return {"links": links, "membw": membw}


# ---------------------------------------------------------------- run state
state_lock = threading.Lock()
run_lock = threading.Lock()
state = {"busy": False, "kind": None, "log": [], "started": 0.0, "result": None,
         "history": [], "cluster": None, "next_id": 1}


def log(msg):
    print(msg, flush=True)
    with state_lock:
        state["log"].append(msg)


def sh(cmd, timeout):
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return p.returncode, p.stdout, p.stderr


def steps_for(n, mode, value):
    if mode == "steps":
        return int(value)
    return math.ceil(float(value) / (R / (n * n)))      # same rule as ./heat


def per_step_guess(p):
    """Seconds per step: measured in this session if possible, else from Part 0."""
    if args.local or p == 1:
        return 1e-4
    with state_lock:
        same = [h for h in state["history"] if h["P"] == p and h["steps"] > 0]
    if same:
        return same[-1]["t_total"] / same[-1]["steps"]
    return 0.1   # about two 50 ms messages per step over Tailscale


def estimate(n, p, mode, value):
    steps = steps_for(n, mode, value)
    secs = 2 * (steps * per_step_guess(p) + (0 if args.local else STARTUP_S))
    return steps, secs


def check_cluster():
    try:
        log("== Where MPI places the ranks")
        p = min(max(len(HOSTS), 1), SLOTS) if not args.local else 2
        code, out, err = sh(mpirun_prefix(p) + ["hostname"], timeout=60)
        names = sorted(out.split())
        placement = {h: names.count(h) for h in dict.fromkeys(names)}
        log("   " + ", ".join(f"{h} x{c}" for h, c in placement.items()) if code == 0
            else "   mpirun failed: " + (err.strip().splitlines() or ["?"])[-1])
        pings = []
        me = socket.gethostname()
        mine = {me.lower(), "heat-" + me.lower()}
        others = [h for h in HOSTS if h.lower() not in mine]
        if others:
            log("== Tailscale ping to the other VMs")

        def ping(h):
            try:
                c, o, e = sh(["tailscale", "ping", "--c", "1", "--timeout", "5s", h], timeout=15)
                text = (o + e).strip().splitlines()
                last = text[-1] if text else ""
                m = re.search(r"via (\S+) in ([\d.]+)ms", last)
                if m:
                    via = m.group(1)
                    return {"host": h, "ok": True, "ms": float(m.group(2)),
                            "path": "DERP relay" if "DERP" in last else "direct", "via": via}
                return {"host": h, "ok": False, "msg": last or "no answer"}
            except (OSError, subprocess.TimeoutExpired) as ex:
                return {"host": h, "ok": False, "msg": str(ex)}

        threads, results = [], [None] * len(others)
        for i, h in enumerate(others):
            t = threading.Thread(target=lambda i=i, h=h: results.__setitem__(i, ping(h)))
            t.start(); threads.append(t)
        for t in threads:
            t.join()
        for r in results:
            pings.append(r)
            log(f"   {r['host']}: " + (f"{r['path']} {r['ms']:.0f} ms" if r["ok"] else r["msg"]))
        with state_lock:
            state["cluster"] = {"placement": placement, "mpirun_ok": code == 0,
                                "pings": pings, "launcher": me, "at": time.strftime("%H:%M:%S")}
    finally:
        with state_lock:
            state["busy"] = False


def run_demo(n, p, decomp, mode, value):
    try:
        with state_lock:
            rid = state["next_id"]; state["next_id"] += 1
        time_opt = ["--steps", str(int(value))] if mode == "steps" else ["--T", str(value)]
        common = ["--N", str(n), "--r", str(R)] + time_opt
        cases = []
        for case in ("1", "2"):
            ser = f"{OUT}/run{rid}_case{case}_serial.bin"
            par = f"{OUT}/run{rid}_case{case}_{decomp}.bin"
            cmd = mpirun_prefix(p) + ["./heat", "--case", case] + common + ["--decomp", decomp, "--out", par]
            log(f"== Case {case}: N={n} P={p} {decomp} {' '.join(time_opt)}")
            log("   $ " + " ".join(cmd))
            t0 = time.time()
            code, out, err = sh(cmd, timeout=900)
            wall = time.time() - t0
            if code != 0:
                log("   FAILED: " + (err.strip().splitlines() or ["(no message)"])[-1])
                cases.append({"case": case, "ok": False, "error": err.strip()[-400:]})
                continue
            kv = parse_kv(out.strip().splitlines()[-1])
            log("   " + out.strip().splitlines()[-1])
            sh(["./heat", "--case", case] + common + ["--decomp", "serial", "--out", ser], timeout=900)
            same = os.path.exists(par) and os.path.exists(ser) and filecmp.cmp(par, ser, shallow=False)
            log("   -> " + ("bit-identical to the serial program" if same else "DIFFERS from the serial program"))
            t_total, t_comm = float(kv.get("t_total", 0)), float(kv.get("t_comm", 0))
            cases.append({"case": case, "ok": True, "identical": same, "kv": kv, "wall": round(wall, 1),
                          "comm_share": round(100 * t_comm / t_total, 2) if t_total > 0 else 0,
                          "field": f"run{rid}_case{case}_{decomp}.bin"})
        ok = [c for c in cases if c["ok"]]
        result = {"id": rid, "N": n, "P": p, "decomp": decomp, "time": " ".join(time_opt), "cases": cases}
        with state_lock:
            state["result"] = result
            for c in ok:
                kv = c["kv"]
                state["history"].append({
                    "id": rid, "case": c["case"], "N": n, "P": p, "decomp": decomp,
                    "grid": f"{kv.get('Py', '')}x{kv.get('Px', '')}" if "Px" in kv else ("strips" if decomp in ("strips", "1d") else ""),
                    "steps": int(kv.get("steps", 0)), "t_total": float(kv.get("t_total", 0)),
                    "t_comp": float(kv.get("t_comp", 0)), "t_comm": float(kv.get("t_comm", 0)),
                    "comm_share": c["comm_share"], "identical": c["identical"]})
    except Exception as ex:   # keep the dashboard alive whatever happens
        log(f"   ERROR: {ex}")
    finally:
        with state_lock:
            state["busy"] = False


def start(kind, target, *a):
    if not run_lock.acquire(blocking=False):
        return False
    try:
        with state_lock:
            if state["busy"]:
                return False
            state.update(busy=True, kind=kind, log=[], started=time.time())
        threading.Thread(target=target, args=a, daemon=True).start()
        return True
    finally:
        run_lock.release()


def field_json(name, maxpts=257):
    path = os.path.join(OUT, os.path.basename(name))
    size = os.path.getsize(path) // 8
    side = math.isqrt(size)
    step = max(1, math.ceil(side / maxpts))
    data = array.array("d")
    with open(path, "rb") as f:
        if step == 1:
            data.frombytes(f.read())
            rows = [data[j * side:(j + 1) * side].tolist() for j in range(side)]
        else:
            rows = []
            for j in range(0, side, step):
                f.seek(j * side * 8)
                row = array.array("d"); row.frombytes(f.read(side * 8))
                rows.append(row[::step].tolist())
    flat = [v for r in rows for v in r]
    return {"N": side - 1, "rows": rows, "min": min(flat), "max": max(flat), "sampled": step}


# ---------------------------------------------------------------- web server
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path == "/":
            return self.send(200, PAGE, "text/html; charset=utf-8")
        if u.path == "/api/state":
            with state_lock:
                s = dict(state, elapsed=round(time.time() - state["started"], 1) if state["busy"] else None)
                s["log"] = list(state["log"]); s["history"] = list(state["history"])
            s.update(hosts=HOSTS, slots=SLOTS, local=args.local, hostfile=args.hostfile,
                     max_seconds=MAX_SECONDS)
            return self.send(200, json.dumps(s))
        if u.path == "/api/context":
            return self.send(200, json.dumps(context()))
        if u.path == "/api/estimate":
            try:
                n, p = int(q["N"][0]), int(q["P"][0])
                steps, secs = estimate(n, p, q["mode"][0], q["value"][0])
                return self.send(200, json.dumps({"steps": steps, "seconds": round(secs)}))
            except (KeyError, ValueError):
                return self.send(400, json.dumps({"error": "bad input"}))
        if u.path == "/api/field":
            try:
                return self.send(200, json.dumps(field_json(q["name"][0])))
            except (KeyError, OSError, ValueError):
                return self.send(404, json.dumps({"error": "no such field"}))
        self.send(404, json.dumps({"error": "not found"}))

    def do_POST(self):
        u = urlparse(self.path)
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)) or 0)
        try:
            req = json.loads(body or b"{}")
        except ValueError:
            req = {}
        if u.path == "/api/check":
            ok = start("check", check_cluster)
            return self.send(200 if ok else 409, json.dumps({"started": ok}))
        if u.path == "/api/run":
            try:
                n, p = int(req["N"]), int(req["P"])
                decomp, mode, value = req["decomp"], req["mode"], req["value"]
                if decomp not in ("strips", "blocks"):
                    raise ValueError("decomposition must be strips or blocks")
                if not 2 <= n <= 8192:
                    raise ValueError("N must be between 2 and 8192")
                if not 1 <= p <= SLOTS:
                    raise ValueError(f"P must be between 1 and {SLOTS} (slots in {args.hostfile})")
                if decomp == "strips" and p > n - 1:
                    raise ValueError("strips need P <= N - 1")
                if mode not in ("steps", "T") or float(value) <= 0:
                    raise ValueError("give a positive number of steps or a positive T")
                steps, secs = estimate(n, p, mode, value)
                if secs > MAX_SECONDS and not req.get("force"):
                    raise ValueError(f"estimated {secs:.0f} s ({steps} steps per case): too long for "
                                     f"the demo. Use steps = 100, or tick 'run anyway'.")
            except (KeyError, ValueError) as ex:
                return self.send(400, json.dumps({"error": str(ex)}))
            ok = start("run", run_demo, n, p, decomp, mode, value)
            return self.send(200 if ok else 409, json.dumps({"started": ok}))
        self.send(404, json.dumps({"error": "not found"}))


PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Heat MPI demo</title>
<style>
:root{--bg:#f5f3ee;--card:#fff;--ink:#0f1b2d;--mute:#5a6782;--line:#e2ded3;--accent:#f28c38;--blue:#2f64c8;--ok:#1f7a3d;--bad:#b3261e}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.45 Inter,system-ui,Segoe UI,Arial,sans-serif}
header{padding:18px 28px;background:var(--ink);color:#f5f3ee;display:flex;gap:24px;align-items:baseline;flex-wrap:wrap}
header h1{margin:0;font-size:22px}header span{color:#b8c4d6}
main{display:grid;grid-template-columns:330px 1fr;gap:20px;padding:20px 28px;max-width:1500px}
@media(max-width:900px){main{grid-template-columns:1fr;padding:16px}}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px 18px;margin-bottom:16px}
h2{font-size:13px;letter-spacing:2px;text-transform:uppercase;color:var(--accent);margin:0 0 10px}
label{display:block;font-size:13px;color:var(--mute);margin:8px 0 3px}
input,select{width:100%;padding:7px 9px;border:1px solid var(--line);border-radius:8px;font:inherit;background:#fff}
.row{display:flex;gap:8px}.row>*{flex:1}
button{font:inherit;font-weight:600;border:0;border-radius:9px;padding:9px 14px;cursor:pointer;background:var(--blue);color:#fff;width:100%;margin-top:10px}
button.alt{background:#fff;color:var(--ink);border:1px solid var(--line)}button:disabled{opacity:.5;cursor:wait}
.presets button{width:auto;margin:6px 6px 0 0;padding:6px 10px;font-size:13px}
.est{font-size:13px;color:var(--mute);margin-top:8px}.err{color:var(--bad);font-size:13px;margin-top:8px}
pre{background:#0f1b2d;color:#dfe6f1;border-radius:10px;padding:12px;font-size:12.5px;max-height:220px;overflow:auto;white-space:pre-wrap;margin:0}
table{border-collapse:collapse;width:100%;font-size:13.5px}th,td{text-align:left;padding:5px 8px;border-bottom:1px solid var(--line)}th{color:var(--mute);font-weight:600}
td.num{text-align:right;font-variant-numeric:tabular-nums}
.maps{display:grid;grid-template-columns:1fr 1fr;gap:16px}@media(max-width:700px){.maps{grid-template-columns:1fr}}
.map canvas{width:100%;aspect-ratio:1;image-rendering:pixelated;border-radius:8px;border:1px solid var(--line)}
.map h3{margin:0 0 6px;font-size:16px}.badge{display:inline-block;padding:2px 9px;border-radius:20px;font-size:12.5px;font-weight:600}
.good{background:#e5f4e4;color:var(--ok)}.bad{background:#fbebeb;color:var(--bad)}
.stats{display:flex;gap:10px;flex-wrap:wrap;margin:8px 0}.stat{background:var(--bg);border-radius:10px;padding:8px 12px;min-width:110px}
.stat b{display:block;font-size:20px}.stat small{color:var(--mute)}
.bar{height:10px;border-radius:6px;background:#dce6f5;overflow:hidden}.bar i{display:block;height:100%;background:var(--accent)}
.legend{display:flex;align-items:center;gap:8px;font-size:12px;color:var(--mute);margin-top:6px}.legend canvas{flex:1;height:10px;border-radius:4px}
ol{padding-left:20px;margin:0}ol li{margin:4px 0}.mute{color:var(--mute);font-size:13px}
#hover{font-size:12.5px;color:var(--mute);min-height:18px}
</style></head><body>
<header><h1>Parallel 2D heat diffusion · live demo</h1><span id="sub">MPI over Tailscale</span></header>
<main>
<div>
 <div class="card"><h2>1 · Cluster</h2>
  <div id="cluster" class="mute">Not checked yet.</div>
  <button class="alt" id="checkBtn" onclick="check()">Check cluster (≈10 s)</button></div>
 <div class="card"><h2>2 · Run Cases 1 and 2</h2>
  <div class="row"><div><label>N (intervals)</label><input id="N" type="number" value="64" min="2" max="8192"></div>
   <div><label>P (processes)</label><input id="P" type="number" value="3" min="1"></div></div>
  <label>Decomposition</label><select id="decomp"><option value="blocks">blocks (2-D, MPI_Cart_create)</option><option value="strips">strips (1-D rows)</option></select>
  <div class="row"><div><label>Stop at</label><select id="mode"><option value="T">final time T</option><option value="steps">number of steps</option></select></div>
   <div><label>Value</label><input id="value" value="0.01"></div></div>
  <label style="display:flex;gap:6px;align-items:center"><input id="force" type="checkbox" style="width:auto"> run anyway if long</label>
  <div class="est" id="est"></div><div class="err" id="err"></div>
  <button id="runBtn" onclick="run()">Run on the cluster</button>
  <div class="presets"><span class="mute">On request:</span><br>
   <button class="alt" onclick="preset(64,3,'blocks','T','0.01')">N 64 · P 3 · blocks</button>
   <button class="alt" onclick="preset(64,3,'strips','T','0.01')">strips</button>
   <button class="alt" onclick="preset(64,6,'blocks','T','0.01')">P 6 (3×2)</button>
   <button class="alt" onclick="preset(1024,3,'blocks','steps','100')">N 1024 · 100 steps</button></div></div>
 <div class="card"><h2>5-minute plan</h2><ol>
  <li>Check cluster: 3 VMs, direct paths <span class="mute">(10 s)</span></li>
  <li>Run N 64, P 3, blocks: both heat maps, bit-identical, t_comm ≈ t_total <span class="mute">(≈45 s)</span></li>
  <li>Explain: halo exchange, ghost layers, why the network dominates <span class="mute">(2 min)</span></li>
  <li>Change N or P on request with the buttons <span class="mute">(≈1 min)</span></li>
  <li>Questions</li></ol></div>
 <div class="card"><h2>Measured (Part 0)</h2><div id="context" class="mute">…</div></div>
</div>
<div>
 <div class="card"><h2>Progress</h2><pre id="log">Ready. Check the cluster, then run.</pre></div>
 <div class="card"><h2>3 · Result</h2><div id="result" class="mute">No run yet.</div></div>
 <div class="card"><h2>Runs this session</h2><div id="history" class="mute">None yet.</div></div>
</div>
</main>
<script>
const $=id=>document.getElementById(id);let S={},lastResult=0,busyBefore=false;
const INF=[[0,0,4],[40,11,84],[101,21,110],[159,42,99],[212,72,66],[245,125,21],[250,193,39],[252,255,164]];
function cmap(t){t=Math.max(0,Math.min(1,t))*(INF.length-1);const i=Math.min(Math.floor(t),INF.length-2),f=t-i,a=INF[i],b=INF[i+1];return a.map((v,k)=>Math.round(v+(b[k]-v)*f));}
function fmt(x,d=3){x=+x;return x>=100?x.toFixed(1):x>=1?x.toFixed(2):x.toPrecision(d);}
async function j(u,o){const r=await fetch(u,o);return [r.status,await r.json()];}
async function check(){$('err').textContent='';const [c]=await j('/api/check',{method:'POST'});if(c==409)$('err').textContent='Busy: wait for the current run.';poll();}
function preset(n,p,d,m,v){$('N').value=n;$('P').value=p;$('decomp').value=d;$('mode').value=m;$('value').value=v;est();}
async function est(){const q=`N=${$('N').value}&P=${$('P').value}&mode=${$('mode').value}&value=${$('value').value}`;
 const [c,e]=await j('/api/estimate?'+q);if(c!=200){$('est').textContent='';return;}
 $('est').innerHTML=`${e.steps} steps per case · about <b>${e.seconds} s</b> for both cases`+(e.seconds>S.max_seconds?' · <span style="color:#b3261e">too long for the demo</span>':'');}
['N','P','mode','value'].forEach(i=>$(i).addEventListener('input',est));
async function run(){$('err').textContent='';const body={N:+$('N').value,P:+$('P').value,decomp:$('decomp').value,mode:$('mode').value,value:$('value').value,force:$('force').checked};
 const [c,r]=await j('/api/run',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
 if(c==400)$('err').textContent=r.error;else if(c==409)$('err').textContent='Busy: wait for the current run.';poll();}
function renderCluster(cl){if(!cl){return;}let h=`<div class="mute">Launcher ${cl.launcher} · checked ${cl.at}</div><table><tr><th>VM</th><th>Ranks (P=${Object.values(cl.placement).reduce((a,b)=>a+b,0)})</th></tr>`;
 for(const [k,v] of Object.entries(cl.placement))h+=`<tr><td>${k}</td><td class="num">${v}</td></tr>`;h+='</table>';
 if(cl.pings.length){h+='<table style="margin-top:8px"><tr><th>Link to</th><th>Path</th><th>RTT</th></tr>';
  for(const p of cl.pings)h+=p.ok?`<tr><td>${p.host}</td><td><span class="badge ${p.path=='direct'?'good':'bad'}">${p.path}</span></td><td class="num">${p.ms.toFixed(0)} ms</td></tr>`:`<tr><td>${p.host}</td><td colspan=2><span class="badge bad">no answer</span></td></tr>`;h+='</table>';}
 if(!cl.mpirun_ok)h+='<div class="err">mpirun could not start on all hosts: see Progress.</div>';$('cluster').innerHTML=h;}
async function drawField(name,canvas,legend){const [c,f]=await j('/api/field?name='+encodeURIComponent(name));if(c!=200)return;
 const rows=f.rows,h=rows.length,w=rows[0].length,lo=0,hi=Math.max(1,f.max);canvas.width=w;canvas.height=h;const ctx=canvas.getContext('2d'),img=ctx.createImageData(w,h);
 for(let y=0;y<h;y++)for(let x=0;x<w;x++){const [r,g,b]=cmap((rows[y][x]-lo)/(hi-lo)),i=4*((h-1-y)*w+x);img.data[i]=r;img.data[i+1]=g;img.data[i+2]=b;img.data[i+3]=255;}
 ctx.putImageData(img,0,0);canvas.onmousemove=e=>{const b=canvas.getBoundingClientRect(),x=Math.floor((e.clientX-b.left)/b.width*w),y=h-1-Math.floor((e.clientY-b.top)/b.height*h);
  if(rows[y]&&rows[y][x]!==undefined)$('hover').textContent=`x = ${(x*f.sampled/f.N).toFixed(3)}, y = ${(y*f.sampled/f.N).toFixed(3)}: u = ${rows[y][x].toFixed(4)}`;};
 const lg=legend.getContext('2d');legend.width=200;legend.height=1;for(let x=0;x<200;x++){const [r,g,b]=cmap(x/199);lg.fillStyle=`rgb(${r},${g},${b})`;lg.fillRect(x,0,1,1);}}
function renderResult(r){if(!r)return;let h=`<div class="mute">Run ${r.id}: N = ${r.N}, P = ${r.P}, ${r.decomp}, ${r.time}</div><div class="maps">`;
 for(const c of r.cases){if(!c.ok){h+=`<div class="map"><h3>Case ${c.case}</h3><div class="err">Failed: ${c.error||''}</div></div>`;continue;}const k=c.kv;
  h+=`<div class="map"><h3>Case ${c.case}: ${c.case=='1'?'four hot edges':'hot top and bottom'} <span class="badge ${c.identical?'good':'bad'}">${c.identical?'bit-identical to serial':'differs from serial'}</span></h3>
  <canvas id="cv${c.case}"></canvas><div class="legend">u = 0<canvas id="lg${c.case}"></canvas>${'1'}</div>
  <div class="stats"><div class="stat"><small>steps</small><b>${k.steps}</b></div><div class="stat"><small>t_total</small><b>${fmt(k.t_total)} s</b></div>
  <div class="stat"><small>t_comp</small><b>${fmt(k.t_comp)} s</b></div><div class="stat"><small>t_comm</small><b>${fmt(k.t_comm)} s</b></div></div>
  <div class="mute">Final time T = ${(+k.T).toPrecision(3)}: heat has spread about ${Math.min(100,100*Math.sqrt(4*k.T)).toFixed(Math.sqrt(4*k.T)<0.01?1:0)} % of the plate width from each hot edge${Math.sqrt(4*k.T)<0.05?' (few steps for this N: only a thin layer at the edges has warmed)':''}.</div>
  <div class="mute">Communication share ${c.comm_share}%${k.Px?` · process grid ${k.Py} × ${k.Px}`:''}</div><div class="bar"><i style="width:${Math.min(100,c.comm_share)}%"></i></div></div>`;}
 h+='</div><div id="hover"></div>';$('result').innerHTML=h;for(const c of r.cases)if(c.ok)drawField(c.field,$('cv'+c.case),$('lg'+c.case));}
function renderHistory(hs){if(!hs.length)return;let h='<table><tr><th>Run</th><th>Case</th><th>N</th><th>P</th><th>Decomp</th><th>Steps</th><th>t_total (s)</th><th>t_comp (s)</th><th>t_comm (s)</th><th>Comm %</th><th>= serial</th></tr>';
 for(const x of hs.slice().reverse())h+=`<tr><td>${x.id}</td><td>${x.case}</td><td class="num">${x.N}</td><td class="num">${x.P}</td><td>${x.decomp}${x.grid&&x.grid!='strips'?' '+x.grid:''}</td><td class="num">${x.steps}</td><td class="num">${fmt(x.t_total)}</td><td class="num">${fmt(x.t_comp)}</td><td class="num">${fmt(x.t_comm)}</td><td class="num">${x.comm_share}</td><td>${x.identical?'✓':'✗'}</td></tr>`;
 $('history').innerHTML=h+'</table>';}
async function poll(){const [,s]=await j('/api/state');S=s;
 $('sub').textContent=s.local?'rehearsal mode: one machine':`hostfile ${s.hostfile} · ${s.hosts.join(', ')} · ${s.slots} slots`;$('P').max=s.slots;
 $('log').textContent=(s.log.length?s.log.join('\n'):'Ready. Check the cluster, then run.')+(s.busy?`\n… running, ${s.elapsed} s`:'');$('log').scrollTop=1e9;
 $('runBtn').disabled=$('checkBtn').disabled=s.busy;renderCluster(s.cluster);
 if(s.result&&s.result.id!=lastResult){lastResult=s.result.id;renderResult(s.result);}renderHistory(s.history);
 if(s.busy||busyBefore)setTimeout(poll,700);busyBefore=s.busy;if(!s.busy)est();}
async function ctx(){const [,c]=await j('/api/context');let h='';
 if(c.links.length){h+='<table><tr><th>Link</th><th>Latency</th><th>Bandwidth</th></tr>';for(const l of c.links)h+=`<tr><td>${l.link}</td><td class="num">${l.ts_ms} ms</td><td class="num">${l.mbps} MB/s</td></tr>`;h+='</table>';}
 if(c.membw.length){h+='<table style="margin-top:8px"><tr><th>VM</th><th>Memory, 1 core</th></tr>';for(const m of c.membw)h+=`<tr><td>${m.vm}</td><td class="num">${m.gbs} GB/s</td></tr>`;h+='</table>';}
 h+='<p class="mute" style="margin:8px 0 0">Inside one VM a message costs 0.25 µs, between VMs about 50 ms: communication should dominate.</p>';$('context').innerHTML=h;}
poll();ctx();
</script></body></html>
"""

if __name__ == "__main__":
    srv = ThreadingHTTPServer(("0.0.0.0", args.port), Handler)
    print(f"Heat demo dashboard on port {args.port} "
          f"({'rehearsal, one machine' if args.local else 'hostfile ' + args.hostfile}).")
    print(f"Open http://localhost:{args.port} in the laptop's browser "
          f"(VirtualBox: forward host port {args.port} to guest port {args.port}).")
    print("Results are also printed here. Stop with Ctrl+C.", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
