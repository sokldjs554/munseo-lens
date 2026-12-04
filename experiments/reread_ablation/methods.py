"""Independent instances of the frozen selective reader and its two ablations."""
from importlib.util import module_from_spec, spec_from_file_location

from experiments.selective import policy


# Complete purpose-of-copy expressions. A longer company name may contain either.
COPY_MARKERS = frozenset(('보관용', '제출용'))


def _without_crops(image, native, blocks, *, keep_partial=False):
    # The original reader tests object identity to detect an unchanged OCR view.
    return native, 0


def _revised_candidates(rows, source, blocks):
    candidates = policy._candidates(rows, source, blocks)
    for candidate in candidates['issuer']:
        # The frozen parser already normalizes Hangul whitespace and Unicode.
        if candidate['rejected'] is None and candidate['value'] in COPY_MARKERS:
            candidate['rejected'] = 'document_copy_marker'
    return candidates


def make_reader(arm):
    """Build once per method. predict(PIL image) returns values, evidence and audit."""
    if arm == 'selective':
        return policy.Reader('selective')
    if arm not in ('native_only', 'revised'):
        raise ValueError(f'Unknown ablation arm {arm!r}')

    # Give this reader its own globals before construction. The frozen reader
    # has no public hooks; process-wide monkeypatches would couple live arms.
    spec = spec_from_file_location(f'{__name__}.{arm}', policy.__file__)
    variant = module_from_spec(spec)
    spec.loader.exec_module(variant)
    if arm == 'native_only':
        variant._regional = _without_crops
    else:
        variant._candidates = _revised_candidates
    return variant.Reader('selective')
