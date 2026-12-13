
import copy
import torch

def prepare_finetune(source_model, mode, lr, weight_decay):
    if mode not in ("head", "all"):
        raise ValueError("mode는 'head' 또는 'all'이어야 합니다.")

    model = copy.deepcopy(source_model)
    trainable = []
    for name, param in model.named_parameters():
        param.requires_grad_(mode == "all" or name.startswith("head."))
        if param.requires_grad:
            trainable.append(param)

    optimizer = torch.optim.AdamW(trainable, lr=lr, weight_decay=weight_decay)
    return model, optimizer

def fit_finetune(model, loader, optimizer, train_one_epoch, epochs, seed):
    def no_augmentation(batch, split, seed):
        return batch

    history = []
    for i in range(epochs):
        stats = train_one_epoch(
            model, loader, optimizer, no_augmentation, seed + 100 * i
        )
        history.append(stats)
    return history
