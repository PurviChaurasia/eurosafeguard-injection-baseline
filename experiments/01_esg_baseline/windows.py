"""Split long text into overlapping windows that fit EuroSafeGuard's classifier.

Why: EuroSafeGuard's input classifier reads only the first 1,024 tokens and its probe only
the last 2,048 (guard.py:127, :178), silently. Scoring each window separately and taking the
highest score means every part of the text is read by both.

Windows are measured in the classifier's own tokens (the Qwen tokenizer it ships with).
We cut the text by characters and check each candidate piece by tokenising it, which is
exactly what the classifier will do with it. 1,000 rather than 1,024 leaves a margin.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

WINDOW_TOKENS = 1000
OVERLAP_TOKENS = 200  # an injection of <= 200 tokens cut by one boundary is whole in the next window

TokenCounter = Callable[[str], int]


@dataclass
class Window:
    index: int
    start_char: int
    end_char: int
    text: str


def load_token_counter(tokenizer_json: Path) -> TokenCounter:
    """Token counter for the classifier's tokenizer.json, working with tokenizers 0.x and 1.x
    (1.0 moved encoding to a compiled tokenizer; the pod may end up with either version)."""
    from tokenizers import Tokenizer
    tok = Tokenizer.from_file(str(tokenizer_json))
    enc = tok.compile() if hasattr(tok, "compile") else tok
    return lambda text: len(enc.encode(text, add_special_tokens=False).ids)


def _last_fitting(lo: int, hi: int, fits: Callable[[int], bool]) -> int:
    """Largest x in [lo, hi] with fits(x) true, assuming fits(lo) is true and fits flips once.

    In practice token counts do not grow perfectly evenly with the text, so fits can flip more
    than once and the answer depends on lo and hi. Every window still fits, but changing these
    bounds changes the windows (and so no longer matches the scores in results/)."""
    while lo < hi:
        mid = (lo + hi + 1) // 2
        lo, hi = (mid, hi) if fits(mid) else (lo, mid - 1)
    return lo


def make_windows(text: str, count: TokenCounter, size: int = WINDOW_TOKENS,
                 overlap: int = OVERLAP_TOKENS) -> list[Window]:
    """Windows of at most `size` tokens covering all of `text`, each overlapping the next by
    about `overlap` tokens. Short text comes back as one window: the whole text.
    Each window's text is an exact slice of the original."""
    if count(text) <= size:
        return [Window(0, 0, len(text), text)]

    windows, start = [], 0
    while True:
        # Furthest end such that text[start:end] still fits in `size` tokens.
        end = _last_fitting(start + 1, len(text), lambda e: count(text[start:e]) <= size)
        windows.append(Window(len(windows), start, end, text[start:end]))
        if end == len(text):
            return windows
        # Next window starts `overlap` tokens before this one ends: the latest start whose
        # piece up to `end` still holds at least `overlap` tokens.
        nxt = _last_fitting(start, end - 1, lambda s: count(text[s:end]) >= overlap)
        start = max(nxt, start + 1)  # always move forward
