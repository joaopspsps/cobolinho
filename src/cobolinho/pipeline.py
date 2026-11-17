"""Orquestração: encadeia os estágios e coleta os diagnósticos de cada um."""

import enum
from dataclasses import dataclass
from functools import cached_property

from .diagnostics import Diagnostic
from .stage0_raw import CobolRawSource
from .stage1_lines import CobolLines
from .stage2_norm import CobolNormSource
from .stage3_tokens import CobolTokens


class Stage(enum.IntEnum):
    """Estágio do pipeline, ordenado pelo número."""

    RAW = 0
    LINES = 1
    NORM = 2
    TOKENS = 3

    @property
    def label(self) -> str:
        """Nome curto do estágio (`raw`, `lines` etc.), usado na CLI e nos diagnósticos."""
        return self.name.lower()


@dataclass(slots=True, frozen=True)
class StageDiagnostic:
    """Diagnóstico com o estágio que o emitiu."""

    stage: Stage
    diagnostic: Diagnostic

    def format(self, source: CobolRawSource) -> str:
        """Formata como `nome:linha:coluna: gravidade: mensagem [estágio]`."""
        return f"{self.diagnostic.format(source)} [{self.stage.label}]"


class Pipeline:
    """Encadeamento lazy dos estágios a partir do texto cru.

    Cada estágio é executado no primeiro acesso à sua saída (e aos estágios anteriores de que
    depende) e reaproveitado depois. Os estágios não se encadeiam sozinhos; isso é feito aqui.
    """

    def __init__(
        self, raw: CobolRawSource, *, include_debug: bool = False, include_other: bool = True
    ) -> None:
        self.raw = raw
        self.include_debug = include_debug
        """Opção do estágio 2 (ver `CobolNormSource.from_lines`)."""
        self.include_other = include_other
        """Opção do estágio 2 (ver `CobolNormSource.from_lines`)."""
        self.diagnostics: list[StageDiagnostic] = []
        """Diagnósticos dos estágios já executados, em ordem de estágio."""

    @cached_property
    def lines(self) -> CobolLines:
        """Saída do estágio 1 (não emite diagnósticos)."""
        return CobolLines.from_raw(self.raw)

    @cached_property
    def norm(self) -> CobolNormSource:
        """Saída do estágio 2."""
        norm = CobolNormSource.from_lines(
            self.lines, include_debug=self.include_debug, include_other=self.include_other
        )
        self._collect(Stage.NORM, norm.diagnostics)
        return norm

    @cached_property
    def tokens(self) -> CobolTokens:
        """Saída do estágio 3."""
        tokens = CobolTokens.from_norm(self.norm)
        self._collect(Stage.TOKENS, tokens.diagnostics)
        return tokens

    def _collect(self, stage: Stage, diagnostics: list[Diagnostic]) -> None:
        # Como cada estágio acessa o anterior antes de rodar, a ordem de estágio é mantida
        self.diagnostics.extend(StageDiagnostic(stage, d) for d in diagnostics)
