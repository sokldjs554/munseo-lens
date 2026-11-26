"""Serve layout logits via Triton on CPU, or benchmark real loopback HTTP requests."""
import argparse
from importlib.metadata import version
import json
from pathlib import Path
from time import perf_counter_ns

import numpy as np
from PIL import Image

from .model import LayoutPredictor, ROOT, ROLES, line_inputs


def check_server(session, port, benchmark):
    from pytriton.client import ModelClient
    from tritonclient.http import InferenceServerClient

    records = json.loads((ROOT / "data/manifest.json").read_text())
    documents = [d for d in records if d["split"] == "val"]
    if not benchmark:
        documents = documents[:1]
    pages = []
    for doc in documents:
        with Image.open(ROOT / doc["image"]) as image:
            inputs = line_inputs(image, [r["box"] for r in doc["regions"]])
        pages.append((doc["id"], *inputs))

    address = f"127.0.0.1:{port}"
    with InferenceServerClient(address) as metadata_client:
        server_version = metadata_client.get_server_metadata()["version"]
    with ModelClient(f"http://{address}", "layout", init_timeout_s=60) as client:
        def direct(crops, geometry):
            return session.logits(crops, geometry)

        def remote(crops, geometry):
            return client.infer_batch(crops=crops, geometry=geometry)["logits"]

        warmup, repetitions = (12, 72) if benchmark else (0, 1)
        rows = []
        first_output = None
        for index in range(-warmup, repetitions):
            name, crops, geometry = pages[index % len(pages)]
            row = {"page": name, "batch_lines": len(crops)}
            runs = [("direct_ort_ms", direct), ("triton_http_ms", remote)]
            if index % 2:
                runs.reverse()
            outputs = {}
            for key, runner in runs:
                start = perf_counter_ns()
                values = runner(crops, geometry)
                stop = perf_counter_ns()
                outputs[key] = values
                row[key] = (stop - start) / 1_000_000
            np.testing.assert_allclose(outputs["direct_ort_ms"], outputs["triton_http_ms"], atol=1e-5, rtol=1e-5)
            if index == 0:
                first_output = outputs["triton_http_ms"]
            if index >= 0:
                rows.append(row)

    report = {"model": "layout", "transport": "Triton V2 HTTP", "page": pages[0][0],
              "roles": [ROLES[i] for i in first_output.argmax(1)], "fp32_parity": True,
              "python_frontend": f"nvidia-pytriton {version('nvidia-pytriton')}",
              "model_runtime": f"ONNX Runtime {version('onnxruntime')} CPUExecutionProvider in Triton Python backend",
              "check": "all paired output logits allclose, atol=rtol=1e-5",
              "server_version": server_version}
    if benchmark:
        report["benchmark"] = {
            "unit": "ms per page batch, precropped tensors resident in client memory",
            "requests_in_flight": 1, "ort_intra_op_threads": 1, "ort_inter_op_threads": 1,
            "warmup_per_path": warmup, "timed_per_path": repetitions, "validation_pages": len(pages),
            "order": "same page on both paths, alternating which runs first",
            "server_scope": "loopback HTTP client call including serialization, transport, scheduling, Python backend, ORT, return and decode",
            "direct_scope": "in-process ORT session call including output retrieval",
            "samples": rows,
            "summary": {key: dict(zip(("p50", "p95"), np.percentile([r[key] for r in rows], [50, 95]).tolist()))
                        for key in ("direct_ort_ms", "triton_http_ms")},
        }
    return report


def main():
    from pytriton.decorators import batch
    from pytriton.model_config import ModelConfig, Tensor
    from pytriton.triton import Triton, TritonConfig

    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--smoke", action="store_true", help="Check one validation page and stop")
    mode.add_argument("--benchmark", action="store_true", help="Time 72 requests on each path and stop")
    parser.add_argument("--output", type=Path, help="Write smoke or benchmark report as JSON")
    parser.add_argument("--port", type=int, default=8900)
    args = parser.parse_args()
    if args.output and not (args.benchmark or args.smoke):
        parser.error("--output requires --smoke or --benchmark")
    session = LayoutPredictor("onnx")

    @batch
    def infer(crops, geometry):
        return {"logits": session.logits(crops, geometry)}

    config = TritonConfig(http_address="127.0.0.1", http_port=args.port, allow_grpc=False,
                          allow_metrics=False, log_verbose=0)
    with Triton(config=config) as server:
        server.bind(model_name="layout", infer_func=infer,
                    inputs=[Tensor(name="crops", dtype=np.float32, shape=(1, 24, 96)),
                            Tensor(name="geometry", dtype=np.float32, shape=(10,))],
                    outputs=[Tensor(name="logits", dtype=np.float32, shape=(4,))],
                    config=ModelConfig(max_batch_size=64), strict=True)
        if args.smoke or args.benchmark:
            server.run()
            report = check_server(session, args.port, args.benchmark)
            if args.output:
                args.output.write_text(json.dumps(report, indent=2) + "\n")
            print(json.dumps(report.get("benchmark", {}).get("summary", report)))
        else:
            server.serve()


if __name__ == "__main__":
    main()
