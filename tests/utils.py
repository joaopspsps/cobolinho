"""Utilidades compartilhadas entre os testes."""

from pathlib import Path
from typing import Any

from cobolinho.pipeline import Pipeline
from cobolinho.stage0_raw import CobolRawSource
from cobolinho.stage1_lines import CobolLines
from cobolinho.stage2_norm import CobolNormSource
from cobolinho.stage3_tokens import CobolTokens

CORPUS_DIR = Path(__file__).parent.parent / "cbl"
CORPUS_NC_FILES = sorted((CORPUS_DIR).glob("NC*.CBL"))


def make_pipeline(text_or_path: str | Path, **kwargs: Any) -> Pipeline:
    if isinstance(text_or_path, Path):
        name = text_or_path.name
        text = text_or_path.read_text(newline="")
    else:
        name = "t"
        text = text_or_path
    return Pipeline(CobolRawSource(name, text), **kwargs)


def make_lines(text_or_path: str | Path) -> CobolLines:
    return make_pipeline(text_or_path).lines


def make_norm(text_or_path: str | Path, **kwargs: Any) -> CobolNormSource:
    return make_pipeline(text_or_path, **kwargs).norm


def make_tokens(text_or_path: str | Path, **kwargs: Any) -> CobolTokens:
    return make_pipeline(text_or_path, **kwargs).tokens
