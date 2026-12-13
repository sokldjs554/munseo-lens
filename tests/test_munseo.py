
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


@pytest.mark.parametrize("mode", ["head", "all"])
def test_finetune_step(mode):
    with torch.random.fork_rng(devices=[]):
        torch.manual_seed(37)
        source = LineRoleNet()
    before = {name: p.detach().clone() for name, p in source.named_parameters()}
    model, opt = prepare_finetune(source, mode, lr=0.001, weight_decay=0.0)
    params = dict(model.named_parameters())
    assert params.keys() == before.keys()
    for name, p in source.named_parameters():
        assert torch.equal(params[name], before[name]), name
        assert params[name].untyped_storage().data_ptr() != p.untyped_storage().data_ptr(), name

    expected = {n for n in params if mode == "all" or n.startswith("head.")}
    assert {n for n, p in params.items() if p.requires_grad} == expected
    assert {id(p) for g in opt.param_groups for p in g["params"]} == {
        id(params[n]) for n in expected
    }

    # One real update on a fixed batch. Some individual ReLUs can be inactive.
    crops = torch.linspace(0, 1, 2 * 24 * 96).reshape(2, 1, 24, 96)
    geometry = torch.linspace(0, 1, 20).reshape(2, 10)
    logits = model(crops, geometry)
    loss = torch.nn.functional.cross_entropy(logits, torch.tensor([0, 3]))
    loss.backward()
    opt.step()
    changed = {n for n, p in params.items() if not torch.equal(p, before[n])}
    assert changed <= expected
    assert {n.split(".")[0] for n in changed} == {n.split(".")[0] for n in expected}
    for name, p in source.named_parameters():
        assert torch.equal(p, before[name]), name
        assert p.grad is None, name


@pytest.mark.parametrize("rss", ["2304 MB", "2304", "-1 kB", "2.5 kB", "2304 kB extra"])
def test_memory_invalid(rss):
    with pytest.raises(ValueError):
        bench.read_memory_mib(f"VmHWM: 4608 kB\nVmRSS: {rss}")


def test_warmup_order(monkeypatch):
    events = []

    def tick():
        events.append("clock")
        return len(events) * 1_000_000

    monkeypatch.setattr(bench, "time", SimpleNamespace(perf_counter_ns=tick))
    bench.time_calls(lambda: events.append("call"), warmup=2, repeats=2)
    assert events == ["call", "call"] + ["clock", "call", "clock"] * 2


def test_train_augmentation():
    x = torch.linspace(0, 1, 2 * 24 * 96).reshape(2, 1, 24, 96)
    batch = {"crop": x.clone(), "target": torch.tensor([0, 3])}
    first = augment_batch(batch, split="train", seed=37)
    same = augment_batch(batch, split="train", seed=37)
    other = augment_batch(batch, split="train", seed=73)
    crop = first["crop"]
    assert torch.equal(batch["crop"], x)
    assert torch.equal(first["target"], torch.tensor([0, 3]))
    assert crop.shape == x.shape and crop.dtype == x.dtype
    assert torch.all((0 <= crop) & (crop <= 1))
    assert not torch.equal(crop, x)
    assert torch.equal(crop, same["crop"])
    assert not torch.equal(crop, other["crop"])
