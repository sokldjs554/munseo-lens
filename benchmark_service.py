"""Loopback HTTP benchmark, measuring the OCR subprocess and document decoding too."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.request
import numpy as np

ROOT = Path(__file__).resolve().parent
VARIANTS = ("baseline", "improved", "onnx", "int8")


def main():
    # Each family/quality pair is represented once per round, selected by ID.
    manifest = json.loads((ROOT / "data/manifest.json").read_text())
    cases = {}
    for d in sorted(manifest, key=lambda doc: doc["id"]):
        if d["split"] == "test":
            cases.setdefault((d["family"], d["quality"]), d)
    payloads = {d["id"]:(ROOT / d["image"]).read_bytes() for d in cases.values()}
    rows = []
    env = {**os.environ,"OMP_NUM_THREADS":"1","OPENBLAS_NUM_THREADS":"1","MKL_NUM_THREADS":"1"}
    with subprocess.Popen([sys.executable,"-u","-m","doclab.service","--port","0"], cwd=ROOT,
                          env=env, stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True) as server:
        try:
            port_line = server.stdout.readline().strip()
            if not port_line.startswith("Munseo Lens listening at http://127.0.0.1:"):
                raise RuntimeError(f"Could not start service ({port_line!r})")
            base = port_line.split()[-1]
            def infer(v, data):
                req = urllib.request.Request(base + "/predict?variant=" + v,data=data,headers={"Content-Type":"image/png"})
                start = time.perf_counter_ns()
                with urllib.request.urlopen(req,timeout=60) as response:
                    content = response.read()
                ms = (time.perf_counter_ns()-start)/1e6
                assert json.loads(content)["variant"] == v
                return ms
            for v in VARIANTS:
                infer(v,next(iter(payloads.values())))
            for repeat in range(3):
                for idx,(doc_id,data) in enumerate(payloads.items()):
                    for shift in range(len(VARIANTS)):
                        v = VARIANTS[(idx+shift+repeat) % len(VARIANTS)]
                        rows.append({"id":doc_id,"repeat":repeat+1,"variant":v,"ms":infer(v,data)})
        finally:
            server.terminate()
    stats = {}
    for v in VARIANTS:
        times = [row["ms"] for row in rows if row["variant"] == v]
        stats[v] = dict(zip(("p50_ms","p95_ms"),np.percentile(times,[50,95]).tolist()))
    result = {"protocol":"Loopback HTTP/1.0; concurrency 1; 1 warm-up per backend, 12 pages x 3 rounds per backend, rotating backend order. PNG bytes in memory through full JSON read; excludes model load, response parsing, training and WAN.",
              "cpu_threads":1,"stats":stats,"requests":rows}
    (ROOT/"experiments/http_benchmark.json").write_text(json.dumps(result,indent=2)+"\n")
    print(stats)


if __name__ == "__main__":
    main()
