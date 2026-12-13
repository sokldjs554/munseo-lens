
import torch
import torch.nn.functional as F

def augment_batch(batch, split, seed):
    if split not in ("train", "val"):
        raise ValueError("split은 'train' 또는 'val'이어야 합니다.")

    result = batch.copy()
    if split == "val":
        return result

    crop = batch["crop"]
    blurred = F.avg_pool2d(
        crop, kernel_size=3, stride=1, padding=1, count_include_pad=False
    )
    mixed = 0.75 * crop + 0.25 * blurred

    generator = torch.Generator().manual_seed(seed)
    noise = torch.randn(
        crop.shape, dtype=crop.dtype, device=crop.device, generator=generator
    )
    result["crop"] = (mixed + 0.03 * noise).clamp(0.0, 1.0)
    return result
