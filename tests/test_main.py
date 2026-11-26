"""Testes da interface com a linha de comando."""

import pytest

from cobolinho.__main__ import STAGE_ARGS, run
from cobolinho.pipeline import Stage
from cobolinho.stage0_raw import CobolRawSource


def test_stage_args_accept_number_and_label() -> None:
    assert STAGE_ARGS["2"] is STAGE_ARGS["norm"] is Stage.NORM
    assert set(STAGE_ARGS) == {"0", "raw", "1", "lines", "2", "norm", "3", "tokens"}


def test_run_tokens_without_diagnostics(capsys: pytest.CaptureFixture[str]) -> None:
    raw = CobolRawSource("t", "000000     STOP RUN.\n")
    assert run(raw, Stage.TOKENS) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    assert "RESERVED_WORD" in captured.out


def test_run_tokens_stage3_diagnostic(capsys: pytest.CaptureFixture[str]) -> None:
    raw = CobolRawSource("t", "000000     COMPUTE X=A+B.\n")
    assert run(raw, Stage.TOKENS) == 1
    assert (
        capsys.readouterr().err == "t:1:20: erro: cadeia de caracteres inválida: X=A+B [tokens]\n"
    )


def test_run_tokens_stage2_diagnostic(capsys: pytest.CaptureFixture[str]) -> None:
    # Só o estágio 2 emite diagnóstico, mas o código de saída deve refletir isso
    raw = CobolRawSource("t", '000000-    "ABC".\n')
    assert run(raw, Stage.TOKENS) == 1
    assert capsys.readouterr().err == (
        "t:1:7: erro: linha de continuação sem linha de código anterior [norm]\n"
    )


def test_run_norm_stage2_diagnostic(capsys: pytest.CaptureFixture[str]) -> None:
    raw = CobolRawSource("t", '000000-    "ABC".\n')
    assert run(raw, Stage.NORM) == 1
    assert "linha de continuação sem linha de código anterior [norm]" in capsys.readouterr().err


def test_run_stops_at_selected_stage(capsys: pytest.CaptureFixture[str]) -> None:
    # O erro léxico não é reportado porque o estágio 3 não é executado
    raw = CobolRawSource("t", "000000     COMPUTE X=A+B.\n")
    assert run(raw, Stage.NORM) == 0
    assert capsys.readouterr() == ("          1 |    COMPUTE X=A+B.\n", "")


def test_run_lines_and_raw(capsys: pytest.CaptureFixture[str]) -> None:
    raw = CobolRawSource("t", "000000*COMENTARIO\n")
    assert run(raw, Stage.LINES) == 0
    assert capsys.readouterr().out == "       1 COMMENT      *|COMENTARIO\n"
    assert run(raw, Stage.RAW) == 0
    assert capsys.readouterr().out == raw.text
