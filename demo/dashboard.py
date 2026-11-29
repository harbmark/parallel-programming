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
            "--mca", "oob_tcp_if_include", "tailscale0",
            # waiting ranks give the CPU back instead of spinning: the 2-vCPU VMs
            # froze under spinning ranks (report, section 6; README, Part 3)
            "--mca", "mpi_yield_when_idle", "1"]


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
         "history": [], "cluster": None, "next_id": 1, "rev": 0, "running_case": None, "case_started": 0.0}
current = {"proc": None, "stopped": False}   # the running command, for the Stop button


def log(msg):
    print(msg, flush=True)
    with state_lock:
        state["log"].append(msg)


def kill_group(proc):
    """Stop a command and everything it started (mpirun and its ranks)."""
    import signal
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(proc.pid, sig)
        except (ProcessLookupError, PermissionError):
            return
        try:
            proc.wait(timeout=3)
            return
        except subprocess.TimeoutExpired:
            pass


def sh(cmd, timeout):
    """Run a command in its own process group; a timeout or Stop kills the group.
    Returns (code, stdout, stderr); code is -1 on timeout and -2 when stopped."""
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            start_new_session=True)
    current["proc"] = proc
    try:
        out, err = proc.communicate(timeout=timeout)
        code = proc.returncode
    except subprocess.TimeoutExpired:
        kill_group(proc)
        out, err = proc.communicate()
        code, err = -1, (err or "") + f"\nno answer within {timeout} s (stopped)"
    finally:
        current["proc"] = None
    if current["stopped"]:
        code, err = -2, "stopped by the Stop button"
    return code, out or "", err or ""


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
    secs = steps * per_step_guess(p) + (0 if args.local else STARTUP_S)   # one case
    return steps, secs


def check_cluster():
    try:
        me = socket.gethostname()
        mine = {me.lower(), "heat-" + me.lower()}
        others = [h for h in HOSTS if h.lower() not in mine]
        pings = []

        def ping(h):
            try:
                c, o, e = sh(["tailscale", "ping", "--c", "1", "--timeout", "5s", h], timeout=12)
                text = (o + e).strip().splitlines()
                last = text[-1] if text else ""
                m = re.search(r"via (\S+) in ([\d.]+)ms", last)
                if m:
                    return {"host": h, "ok": True, "ms": float(m.group(2)),
                            "path": "DERP relay" if "DERP" in last else "direct"}
                return {"host": h, "ok": False, "msg": last or "no answer"}
            except OSError as ex:
                return {"host": h, "ok": False, "msg": str(ex)}

        if others:
            log("== Tailscale ping to the other VMs")
            for h in others:          # one after the other: sh() tracks one process
                r = ping(h)
                pings.append(r)
                log(f"   {h}: " + (f"{r['path']} {r['ms']:.0f} ms" if r["ok"] else "NO ANSWER (" + r["msg"] + ")"))
                if current["stopped"]:
                    break
        down = [r["host"] for r in pings if not r["ok"]]
        placement, code = {}, 1
        if down:
            log("   Not starting MPI: " + ", ".join(down) + " did not answer. Start that VM (and Tailscale on it), then check again.")
        elif not current["stopped"]:
            log("== Where MPI places the ranks")
            p = min(max(len(HOSTS), 1), SLOTS) if not args.local else 2
            code, out, err = sh(mpirun_prefix(p) + ["hostname"], timeout=20)
            names = sorted(out.split())
            placement = {h: names.count(h) for h in dict.fromkeys(names)}
            log("   " + ", ".join(f"{h} x{c}" for h, c in placement.items()) if code == 0
                else "   mpirun failed: " + (err.strip().splitlines() or ["?"])[-1])
        with state_lock:
            state["cluster"] = {"placement": placement, "mpirun_ok": code == 0, "down": down,
                                "pings": pings, "launcher": me, "at": time.strftime("%H:%M:%S")}
    except Exception as ex:
        log(f"   ERROR: {ex}")
    finally:
        with state_lock:
            state["busy"] = False


def run_demo(n, p, decomp, mode, value, which=("1", "2")):
    try:
        with state_lock:
            rid = state["next_id"]; state["next_id"] += 1
        time_opt = ["--steps", str(int(value))] if mode == "steps" else ["--T", str(value)]
        common = ["--N", str(n), "--r", str(R)] + time_opt
        cases = []
        head = {"id": rid, "N": n, "P": p, "decomp": decomp, "time": " ".join(time_opt), "which": list(which)}

        def publish(running):
            with state_lock:
                state["result"] = dict(head, cases=list(cases))
                state["running_case"] = running
                state["case_started"] = time.time()
                state["rev"] += 1
        for case in which:
            if current["stopped"]:
                break
            ser = f"{OUT}/run{rid}_case{case}_serial.bin"
            par = f"{OUT}/run{rid}_case{case}_{decomp}.bin"
            cmd = mpirun_prefix(p) + ["./heat", "--case", case] + common + ["--decomp", decomp, "--out", par]
            publish(case)
            log(f"== Case {case}: N={n} P={p} {decomp} {' '.join(time_opt)}")
            log("   $ " + " ".join(cmd))
            t0 = time.time()
            code, out, err = sh(cmd, timeout=900)
            wall = time.time() - t0
            if code != 0:
                log("   STOPPED" if code == -2 else "   FAILED: " + (err.strip().splitlines() or ["(no message)"])[-1])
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
        publish(None)
        ok = [c for c in cases if c["ok"]]
        result = dict(head, cases=cases)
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
            state["running_case"] = None


def start(kind, target, *a):
    if not run_lock.acquire(blocking=False):
        return False
    try:
        with state_lock:
            if state["busy"]:
                return False
            state.update(busy=True, kind=kind, log=[], started=time.time())
            current["stopped"] = False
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
                s = dict(state, elapsed=round(time.time() - state["started"], 1) if state["busy"] else None,
                         case_elapsed=round(time.time() - state["case_started"]) if state["running_case"] else None)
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
                return self.send(200, json.dumps({"steps": steps, "seconds": round(secs), "both": round(2 * secs)}))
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
        if u.path == "/api/stop":
            with state_lock:
                busy = state["busy"]
            if busy:
                current["stopped"] = True
                proc = current["proc"]
                if proc:
                    threading.Thread(target=kill_group, args=(proc,), daemon=True).start()
                log("   Stop requested.")
            return self.send(200, json.dumps({"stopping": busy}))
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
                which = [c for c in ("1", "2") if c in req.get("cases", ["1", "2"])]
                if not which:
                    raise ValueError("choose Case 1, Case 2 or both")
                steps, secs = estimate(n, p, mode, value)
                secs *= len(which)
                if secs > MAX_SECONDS and not req.get("force"):
                    raise ValueError(f"estimated {secs:.0f} s ({steps} steps per case): too long for "
                                     f"the demo. Use steps = 100, or tick 'run anyway'.")
            except (KeyError, ValueError) as ex:
                return self.send(400, json.dumps({"error": str(ex)}))
            ok = start("run", run_demo, n, p, decomp, mode, value, tuple(which))
            return self.send(200 if ok else 409, json.dumps({"started": ok}))
        self.send(404, json.dumps({"error": "not found"}))


PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Heat MPI demo</title>
<style>
:root{--bg:#0b1524;--panel:#13223a;--panel2:#1a2d4a;--ink:#f5f3ee;--mute:#8fa3bf;--line:#253a5c;--accent:#f28c38;--blue:#6fa4ff;--ok:#4cc38a;--bad:#ff6b5e}
*{box-sizing:border-box}html,body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.4 Inter,system-ui,"Segoe UI",Arial,sans-serif}
.wrap{max-width:1600px;margin:0 auto;padding:18px 24px 24px}
header{display:flex;align-items:center;gap:20px;flex-wrap:wrap;margin-bottom:16px}
header h1{font-size:24px;margin:0;font-weight:700;letter-spacing:-.3px}header h1 span{color:var(--accent)}
.cluster{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-left:auto}
.chip{background:var(--panel);border:1px solid var(--line);border-radius:20px;padding:5px 12px;font-size:13px;white-space:nowrap}
.chip b{font-weight:600}.chip.ok{border-color:#2f6b52}.chip.ok i{color:var(--ok);font-style:normal}.chip.bad{border-color:#7a3530}.chip.bad i{color:var(--bad);font-style:normal}
.chip.mute{color:var(--mute)}
button{font:inherit;font-weight:600;border:0;border-radius:10px;cursor:pointer}
.btn{background:var(--panel2);color:var(--ink);border:1px solid var(--line);padding:7px 14px;font-size:13.5px}
.btn:hover{border-color:var(--blue)}button:disabled{opacity:.45;cursor:wait}
.controls{background:var(--panel);border:1px solid var(--line);border-radius:16px;padding:14px 18px;display:flex;gap:18px;align-items:flex-end;flex-wrap:wrap}
.f label{display:block;font-size:12px;color:var(--mute);margin-bottom:5px;text-transform:uppercase;letter-spacing:1px}
.f input{width:96px;background:var(--bg);color:var(--ink);border:1px solid var(--line);border-radius:9px;padding:8px 10px;font:inherit;font-size:16px}
.seg{display:inline-flex;background:var(--bg);border:1px solid var(--line);border-radius:10px;padding:3px}
.seg button{background:transparent;color:var(--mute);padding:6px 14px;border-radius:7px;font-size:14px}
.seg button.on{background:var(--panel2);color:var(--ink);box-shadow:inset 0 0 0 1px var(--blue)}
.stop{background:#5a1f1b;border-color:#a8433b;padding:10px 18px;font-size:15px}
.one{padding:5px 12px;font-size:13px;border-color:var(--accent);color:var(--accent)}
.run{background:var(--accent);color:#1b1206;padding:10px 26px;font-size:16px;border-radius:11px}
.side{display:flex;flex-direction:column;gap:6px;margin-left:auto;align-items:flex-end}
.est{font-size:13px;color:var(--mute)}.est b{color:var(--ink)}.err{color:var(--bad);font-size:13px}
.presets{display:flex;gap:6px;flex-wrap:wrap;align-items:center;margin-top:10px;font-size:13px;color:var(--mute)}
.presets .btn{padding:5px 11px;font-size:13px}
.force{display:inline-flex;gap:6px;align-items:center;margin-left:10px}
.maps{display:grid;grid-template-columns:1fr 1fr;gap:18px;margin:16px 0}
.map{min-width:0;background:var(--panel);border:1px solid var(--line);border-radius:16px;padding:14px 16px;display:flex;flex-direction:column;align-items:center}
.map .top{width:100%;display:flex;justify-content:space-between;align-items:baseline;gap:10px;margin-bottom:10px}
.map h3{margin:0;font-size:17px}.map h3 small{color:var(--mute);font-weight:400;font-size:13px;margin-left:6px}
.badge{font-size:12.5px;font-weight:600;padding:3px 10px;border-radius:20px;white-space:nowrap}
.good{background:rgba(76,195,138,.15);color:var(--ok)}.badb{background:rgba(255,107,94,.15);color:var(--bad)}.wait{background:rgba(143,163,191,.15);color:var(--mute)}
.canvasbox{position:relative;width:min(100%,44vh);aspect-ratio:1}
.canvasbox canvas{width:100%;height:100%;image-rendering:pixelated;border-radius:10px;display:block}
.placeholder{position:absolute;inset:0;border-radius:10px;border:1px dashed var(--line);display:flex;align-items:center;justify-content:center;color:var(--mute);text-align:center;padding:20px;font-size:14px}
.legend{width:min(100%,44vh);display:flex;align-items:center;gap:8px;font-size:12px;color:var(--mute);margin-top:6px}.legend canvas{flex:1 1 0;width:0;min-width:0;height:8px;border-radius:4px}
.stats{width:100%;display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin-top:12px}
.stat{background:var(--bg);border-radius:10px;padding:8px 10px}.stat small{display:block;color:var(--mute);font-size:11.5px;text-transform:uppercase;letter-spacing:.8px}
.stat b{font-size:19px;font-variant-numeric:tabular-nums}
.share{width:100%;margin-top:10px}.share .lbl{display:flex;justify-content:space-between;font-size:13px;color:var(--mute);margin-bottom:4px}.share .lbl b{color:var(--accent)}
.bar{height:10px;border-radius:6px;background:var(--blue);overflow:hidden;display:flex;justify-content:flex-end}.bar i{display:block;height:100%;background:var(--accent)}
.note{width:100%;font-size:12.5px;color:var(--mute);margin-top:8px}
.bottom{display:grid;grid-template-columns:1.25fr 1.25fr .9fr;gap:18px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:16px;padding:12px 16px;min-width:0}
.card h2{font-size:12px;letter-spacing:1.5px;text-transform:uppercase;color:var(--accent);margin:0 0 8px}
pre{margin:0;background:var(--bg);border-radius:10px;padding:10px 12px;font:12px/1.45 ui-monospace,Consolas,monospace;color:#c9d6ea;height:170px;overflow:auto;white-space:pre-wrap}
table{border-collapse:collapse;width:100%;font-size:13px}th,td{padding:4px 6px;border-bottom:1px solid var(--line);text-align:left;white-space:nowrap}th{color:var(--mute);font-weight:500}
td.n{text-align:right;font-variant-numeric:tabular-nums}.scroll{max-height:170px;overflow:auto}
.mute{color:var(--mute);font-size:13px}
#hover{height:18px;font-size:12.5px;color:var(--mute);text-align:center;margin-top:-8px;margin-bottom:8px}
@media(max-width:1100px){.maps,.bottom{grid-template-columns:1fr}.side{margin-left:0;align-items:flex-start}}
</style></head><body><div class="wrap">
<header><h1>Parallel 2D heat diffusion <span>· live on the cluster</span></h1>
 <div class="cluster" id="cluster"><span class="chip mute" id="hostinfo">…</span></div>
 <button class="btn" id="checkBtn" onclick="check()">Check cluster</button></header>

<section class="controls">
 <div class="f"><label>N</label><input id="N" type="number" value="64" min="2" max="8192"></div>
 <div class="f"><label>P</label><input id="P" type="number" value="3" min="1"></div>
 <div class="f"><label>Decomposition</label><div class="seg" id="decompSeg"><button data-v="blocks" class="on">Blocks</button><button data-v="strips">Strips</button></div></div>
 <div class="f"><label>Stop at</label><div class="seg" id="modeSeg"><button data-v="T" class="on">Time T</button><button data-v="steps">Steps</button></div></div>
 <div class="f"><label id="valueLbl">T</label><input id="value" value="0.01"></div>
 <div class="side"><div class="est" id="est"></div><div class="err" id="err"></div>
  <div style="display:flex;gap:8px"><button class="btn stop" id="stopBtn" onclick="stopRun()" style="display:none">Stop</button>
  <button class="run" id="runBtn" onclick="run(['1','2'])">Run both cases</button></div></div>
 <div class="presets" style="width:100%">Quick:
  <button class="btn" onclick="preset(64,3,'blocks','T','0.01')">N 64 · P 3 · blocks</button>
  <button class="btn" onclick="preset(64,3,'strips','T','0.01')">N 64 · P 3 · strips</button>
  <button class="btn" onclick="preset(64,6,'blocks','T','0.01')">P 6 · 3×2 blocks</button>
  <button class="btn" onclick="preset(1024,3,'blocks','steps','100')">N 1024 · 100 steps</button>
  <label class="force"><input id="force" type="checkbox"> run anyway if long</label></div>
</section>

<section class="maps">
 <div class="map" id="m1"><div class="top"><h3>Case 1<small>four hot edges</small></h3><span style="display:flex;gap:8px;align-items:center"><span class="badge wait" id="b1">not run</span><button class="btn one" id="run1" onclick="run(['1'])">Run Case 1</button></span></div>
  <div class="canvasbox"><canvas id="cv1"></canvas><div class="placeholder" id="ph1">Run to see the temperature field</div></div>
  <div class="legend">0<canvas id="lg1"></canvas>1</div><div id="s1" style="width:100%"></div></div>
 <div class="map" id="m2"><div class="top"><h3>Case 2<small>hot top and bottom, cold sides</small></h3><span style="display:flex;gap:8px;align-items:center"><span class="badge wait" id="b2">not run</span><button class="btn one" id="run2" onclick="run(['2'])">Run Case 2</button></span></div>
  <div class="canvasbox"><canvas id="cv2"></canvas><div class="placeholder" id="ph2">Run to see the temperature field</div></div>
  <div class="legend">0<canvas id="lg2"></canvas>1</div><div id="s2" style="width:100%"></div></div>
</section>
<div id="hover"></div>

<section class="bottom">
 <div class="card"><h2>Progress</h2><pre id="log">Ready. Check the cluster, then run.</pre></div>
 <div class="card"><h2>Runs this session</h2><div class="scroll" id="history"><span class="mute">None yet.</span></div></div>
 <div class="card"><h2>Measured network and memory</h2><div id="context" class="mute">…</div></div>
</section>
</div>
<script>
const $=id=>document.getElementById(id);let S={},lastRev=-1,lastId=0,busyBefore=false,decomp='blocks',mode='T';
const INF=[[0,0,4],[40,11,84],[101,21,110],[159,42,99],[212,72,66],[245,125,21],[250,193,39],[252,255,164]];
function cmap(t){t=Math.max(0,Math.min(1,t))*(INF.length-1);const i=Math.min(Math.floor(t),INF.length-2),f=t-i,a=INF[i],b=INF[i+1];return a.map((v,k)=>Math.round(v+(b[k]-v)*f));}
function fmt(x){x=+x;return x>=100?x.toFixed(0):x>=10?x.toFixed(1):x>=1?x.toFixed(2):x.toPrecision(2);}
async function j(u,o){const r=await fetch(u,o);return [r.status,await r.json()];}
function seg(id,cb){$(id).querySelectorAll('button').forEach(b=>b.onclick=()=>{$(id).querySelectorAll('button').forEach(x=>x.classList.remove('on'));b.classList.add('on');cb(b.dataset.v);est();});}
function setSeg(id,v){$(id).querySelectorAll('button').forEach(b=>b.classList.toggle('on',b.dataset.v==v));}
seg('decompSeg',v=>decomp=v);seg('modeSeg',v=>{mode=v;$('valueLbl').textContent=v=='T'?'T':'Steps';});
for(const k of [1,2]){const lg=$('lg'+k);lg.width=200;lg.height=1;const c=lg.getContext('2d');for(let x=0;x<200;x++){const [r,g,b]=cmap(x/199);c.fillStyle=`rgb(${r},${g},${b})`;c.fillRect(x,0,1,1);}}
async function stopRun(){await j('/api/stop',{method:'POST'});poll();}
async function check(){$('err').textContent='';const [c]=await j('/api/check',{method:'POST'});if(c==409)$('err').textContent='Busy: wait for the current run.';poll();}
function preset(n,p,d,m,v){$('N').value=n;$('P').value=p;decomp=d;mode=m;setSeg('decompSeg',d);setSeg('modeSeg',m);$('valueLbl').textContent=m=='T'?'T':'Steps';$('value').value=v;est();}
async function est(){const q=`N=${$('N').value}&P=${$('P').value}&mode=${mode}&value=${$('value').value}`;const [c,e]=await j('/api/estimate?'+q);
 if(c!=200){$('est').textContent='';return;}$('est').innerHTML=`${e.steps} steps · about <b>${e.seconds} s</b> per case, <b>${e.both} s</b> for both`+(e.both>S.max_seconds?' · <span style="color:var(--bad)">too long for the demo</span>':'');}
['N','P','value'].forEach(i=>$(i).addEventListener('input',est));
async function run(which){$('err').textContent='';const body={N:+$('N').value,P:+$('P').value,decomp,mode,value:$('value').value,force:$('force').checked,cases:which};
 const [c,r]=await j('/api/run',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
 if(c==400)$('err').textContent=r.error;else if(c==409)$('err').textContent='Busy: wait for the current run.';
 else{resetMaps(which);which.forEach((k,i)=>{$('b'+k).className='badge wait';$('b'+k).textContent=i==0?'starting…':'next';});}poll();}
function renderCluster(s){const cl=s.cluster;let h='';
 if(!cl){h=`<span class="chip mute">${s.local?'rehearsal: one machine':s.hosts.join(' · ')+' · '+s.slots+' slots'}</span>`;}
 else{for(const [k,v] of Object.entries(cl.placement))h+=`<span class="chip"><b>${k}</b> · ${v} rank${v>1?'s':''}</span>`;
  for(const p of cl.pings)h+=p.ok?`<span class="chip ${p.path=='direct'?'ok':'bad'}">→ ${p.host} <i>${p.path}</i> ${p.ms.toFixed(0)} ms</span>`:`<span class="chip bad">→ ${p.host} <i>no answer</i></span>`;
  if(cl.down&&cl.down.length)h+=`<span class="chip bad"><i>${cl.down.join(', ')} not answering</i></span>`;
  else if(!cl.mpirun_ok)h+='<span class="chip bad"><i>mpirun failed: see Progress</i></span>';}
 $('cluster').innerHTML=h;}
async function drawField(name,k){const [c,f]=await j('/api/field?name='+encodeURIComponent(name));if(c!=200)return;
 const rows=f.rows,h=rows.length,w=rows[0].length,hi=Math.max(1,f.max),canvas=$('cv'+k);canvas.width=w;canvas.height=h;const ctx=canvas.getContext('2d'),img=ctx.createImageData(w,h);
 for(let y=0;y<h;y++)for(let x=0;x<w;x++){const [r,g,b]=cmap(rows[y][x]/hi),i=4*((h-1-y)*w+x);img.data[i]=r;img.data[i+1]=g;img.data[i+2]=b;img.data[i+3]=255;}
 ctx.putImageData(img,0,0);$('ph'+k).style.display='none';
 canvas.onmousemove=e=>{const b=canvas.getBoundingClientRect(),x=Math.floor((e.clientX-b.left)/b.width*w),y=h-1-Math.floor((e.clientY-b.top)/b.height*h);
  if(rows[y]&&rows[y][x]!==undefined)$('hover').textContent=`Case ${k}: x = ${(x*f.sampled/f.N).toFixed(3)}, y = ${(y*f.sampled/f.N).toFixed(3)}, u = ${rows[y][x].toFixed(4)}`;};
 canvas.onmouseleave=()=>$('hover').textContent='';}
function resetMaps(which){for(const k of which.map(Number)){$('ph'+k).style.display='';$('ph'+k).textContent='Running on the cluster…';$('s'+k).innerHTML='';const c=$('cv'+k);c.getContext('2d').clearRect(0,0,c.width,c.height);}}
function renderResult(r){if(!r)return;for(const c of r.cases){const k=c.case,b=$('b'+k);
  if(!c.ok){const st=(c.error||'').includes('stopped');b.className='badge '+(st?'wait':'badb');b.textContent=st?'stopped':'failed';$('s'+k).innerHTML=`<div class="note" style="color:var(--bad)">${(c.error||'').replace(/</g,'&lt;')}</div>`;continue;}
  const kv=c.kv,spread=Math.sqrt(4*kv.T);b.className='badge '+(c.identical?'good':'badb');b.textContent=c.identical?'✓ bit-identical to serial':'differs from serial';
  $('s'+k).innerHTML=`<div class="stats"><div class="stat"><small>steps</small><b>${kv.steps}</b></div><div class="stat"><small>total</small><b>${fmt(kv.t_total)} s</b></div>
   <div class="stat"><small>compute</small><b>${fmt(kv.t_comp)} s</b></div><div class="stat"><small>communicate</small><b>${fmt(kv.t_comm)} s</b></div></div>
   <div class="share"><div class="lbl"><span>compute</span><span><b>${c.comm_share}%</b> of the time communicating</span></div><div class="bar"><i style="width:${Math.min(100,c.comm_share)}%"></i></div></div>
   <div class="note">N = ${r.N} · P = ${r.P} · ${r.decomp}${kv.Px?` (${kv.Py} × ${kv.Px} grid)`:''} · T = ${(+kv.T).toPrecision(3)}${spread<0.05?' · few steps for this N: only a thin layer at the hot edges has warmed':''}</div>`;
  drawField(c.field,k);}}
function renderHistory(hs){if(!hs.length)return;let h='<table><tr><th>#</th><th>Case</th><th>N</th><th>P</th><th>Decomp</th><th>Steps</th><th>Total s</th><th>Comm %</th><th>= serial</th></tr>';
 for(const x of hs.slice().reverse())h+=`<tr><td>${x.id}</td><td>${x.case}</td><td class="n">${x.N}</td><td class="n">${x.P}</td><td>${x.decomp}${x.grid&&x.grid!='strips'?' '+x.grid:''}</td><td class="n">${x.steps}</td><td class="n">${fmt(x.t_total)}</td><td class="n">${x.comm_share}</td><td>${x.identical?'✓':'✗'}</td></tr>`;
 $('history').innerHTML=h+'</table>';}
async function poll(){const [,s]=await j('/api/state');S=s;$('P').max=s.slots;
 $('log').textContent=(s.log.length?s.log.join('\n'):'Ready. Check the cluster, then run.')+(s.busy?`\n… running, ${s.elapsed} s`:'');$('log').scrollTop=1e9;
 $('runBtn').disabled=$('checkBtn').disabled=$('run1').disabled=$('run2').disabled=s.busy;$('stopBtn').style.display=s.busy?'':'none';
 if(!s.busy)for(const k of [1,2]){const t=$('b'+k).textContent;if(t.startsWith('running')||t=='next'||t=='starting…'){$('b'+k).className='badge wait';$('b'+k).textContent='stopped';}}renderCluster(s);
 if(s.result&&s.rev!=lastRev){lastRev=s.rev;if(s.result.id!=lastId){lastId=s.result.id;resetMaps(s.result.which||['1','2']);}renderResult(s.result);}
 if(s.busy&&s.running_case){const b=$('b'+s.running_case);b.className='badge wait';b.textContent=`running · ${s.case_elapsed} s`;
  const o=s.running_case=='1'?'2':'1';if((s.result.which||[]).includes(o)&&!s.result.cases.find(c=>c.case==o)){$('b'+o).className='badge wait';$('b'+o).textContent='next';}}
 renderHistory(s.history);
 if(s.busy||busyBefore)setTimeout(poll,700);busyBefore=s.busy;if(!s.busy)est();}
async function ctx(){const [,c]=await j('/api/context');let h='<table><tr><th>Link</th><th>Latency</th><th>Bandwidth</th></tr>';
 for(const l of c.links)h+=`<tr><td>${l.link}</td><td class="n">${l.ts_ms} ms</td><td class="n">${l.mbps} MB/s</td></tr>`;
 h+='</table><table style="margin-top:6px"><tr><th>Memory, 1 core</th><th></th></tr>';for(const m of c.membw)h+=`<tr><td>${m.vm}</td><td class="n">${m.gbs} GB/s</td></tr>`;
 h+='</table><div class="mute" style="margin-top:6px">Inside one VM a message takes 0.25 µs; between VMs about 50 ms.</div>';$('context').innerHTML=h;}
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
