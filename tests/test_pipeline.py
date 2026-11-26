"""Testes da orquestração dos estágios."""

from cobolinho.pipeline import Stage

from .utils import make_pipeline

# Erro no estágio 2 (continuação na linha 2) e no estágio 3 (literal sem fechamento na linha 1)
TEXT_WITH_ERRORS = """\
000000     DISPLAY "X
000000-
000000     STOP RUN."""


def test_stage_order_and_label() -> None:
    assert list(Stage) == [Stage.RAW, Stage.LINES, Stage.NORM, Stage.TOKENS]
    assert [s.label for s in Stage] == ["raw", "lines", "norm", "tokens"]


def test_stages_run_lazily_and_once() -> None:
    pipeline = make_pipeline(TEXT_WITH_ERRORS)
    assert pipeline.diagnostics == []

    norm = pipeline.norm
    assert [d.stage for d in pipeline.diagnostics] == [Stage.NORM]

    tokens = pipeline.tokens
    assert pipeline.norm is norm
    assert pipeline.tokens is tokens
    assert tokens.norm is norm
    assert [d.stage for d in pipeline.diagnostics] == [Stage.NORM, Stage.TOKENS]


def test_diagnostics_keep_stage_order_when_later_stage_runs_first() -> None:
    pipeline = make_pipeline(TEXT_WITH_ERRORS)
    _ = pipeline.tokens
    assert [d.stage for d in pipeline.diagnostics] == [Stage.NORM, Stage.TOKENS]


def test_diagnostic_format_shows_stage() -> None:
    pipeline = make_pipeline(TEXT_WITH_ERRORS)
    _ = pipeline.tokens
    assert [d.format(pipeline.raw) for d in pipeline.diagnostics] == [
        't:2:7: erro: continuação de literal deve começar com " [norm]',
        "t:1:20: erro: literal alfanumérico sem aspa de fechamento [tokens]",
    ]


def test_options_reach_stage2() -> None:
    text = "000000D    DISPLAY X."
    assert make_pipeline(text).tokens.tokens == []
    assert len(make_pipeline(text, include_debug=True).tokens) == 3
