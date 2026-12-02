"""Progress bars and stage logs on stderr, so stdout stays parseable JSON."""

from __future__ import annotations

import sys
from typing import Iterable, TypeVar

from tqdm import tqdm

T = TypeVar("T")
_enabled = True


def configure(enabled: bool) -> None:
    global _enabled
    _enabled = enabled


def enabled() -> bool:
    return _enabled


def log(message: str) -> None:
    if _enabled:
        print(message, file=sys.stderr, flush=True)


def bar(iterable: Iterable[T], total: int | None = None, desc: str = "") -> Iterable[T]:
    return tqdm(
        iterable,
        total=total,
        desc=desc,
        unit="it",
        file=sys.stderr,
        disable=not _enabled,
        dynamic_ncols=True,
        leave=True,
        mininterval=0.2,
    )
