
import time
import numpy as np

def time_calls(fn, warmup, repeats):
    if warmup < 0 or repeats < 1:
        raise ValueError("warmup은 0 이상, repeats는 1 이상이어야 합니다.")

    for _ in range(warmup):
        fn()

    samples = []
    for _ in range(repeats):
        start_ns = time.perf_counter_ns()
        fn()
        elapsed_ns = time.perf_counter_ns() - start_ns
        samples.append(elapsed_ns / 1_000_000)
    return samples

def summarize_ms(samples):
    if len(samples) == 0:
        raise ValueError("측정값이 비어 있습니다.")
    p50, p95 = np.percentile(samples, [50, 95])
    return {"p50": float(p50), "p95": float(p95)}

def read_memory_mib(status_text):
    fields = {"VmRSS": "rss", "VmHWM": "peak"}
    memory = {}
    for line in status_text.splitlines():
        name, separator, value = line.partition(":")
        if not separator or name not in fields:
            continue
        parts = value.split()
        if len(parts) != 2 or parts[1] != "kB" or not parts[0].isdigit():
            raise ValueError(f"{name} 값을 kB 단위로 읽을 수 없습니다.")
        memory[fields[name]] = int(parts[0]) / 1024

    if len(memory) != 2:
        raise ValueError("VmRSS와 VmHWM이 모두 필요합니다.")
    return memory
