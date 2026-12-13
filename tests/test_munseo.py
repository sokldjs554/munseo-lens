
from types import SimpleNamespace
import pytest
import torch
from experiments.layout_hands_on import my_benchmark as bench
from experiments.layout_hands_on.my_augment import augment_batch
from experiments.layout_hands_on.my_finetune import prepare_finetune
from experiments.layout_hands_on.runtime_net import LineRoleNet


def test_val_unchanged():
    x = torch.rand(2, 1, 24, 96)
    before = x.clone()
    result = augment_batch({"crop": x}, split="val", seed=37)

    assert torch.equal(result["crop"], before)
    assert torch.equal(x, before)


def test_head_only():
    original = LineRoleNet()
    model, optimizer = prepare_finetune(
        original, mode="head", lr=0.001, weight_decay=0.0
    )

    assert model is not original
    assert all(p.requires_grad for p in original.parameters())
    for name, param in model.named_parameters():
        assert param.requires_grad == name.startswith("head."), name

    optimized = {id(p) for group in optimizer.param_groups for p in group["params"]}
    assert optimized == {id(p) for p in model.head.parameters()}


def test_timing(monkeypatch):
    ticks = iter([0, 1_250_000, 2_000_000, 2_500_000])
    clock = SimpleNamespace(perf_counter_ns=lambda: next(ticks))
    monkeypatch.setattr(bench, "time", clock)
    calls = []

    def fn():
        calls.append(1)

    samples = bench.time_calls(fn, warmup=2, repeats=2)
    assert len(calls) == 4
    assert samples == pytest.approx([1.25, 0.5])


def test_percentiles():
    stats = bench.summarize_ms([10, 0, 5])
    assert stats["p50"] == pytest.approx(5.0)
    assert stats["p95"] == pytest.approx(9.5)


@pytest.mark.parametrize("status", ["VmRSS: 2048 kB", "VmHWM: 4096 kB"],
                         ids=["rss_only", "peak_only"])
def test_memory_missing(status):
    with pytest.raises(ValueError):
        bench.read_memory_mib(status)


def test_memory_valid():
    status = "Name: python\nVmHWM: 4608 kB\nVmRSS: 2304 kB"

    result = bench.read_memory_mib(status)

    assert result["rss"] == 2.25
    assert result["peak"] == 4.5
