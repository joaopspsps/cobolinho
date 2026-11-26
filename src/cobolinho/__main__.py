import argparse
import inspect
import sys
import textwrap
from pathlib import Path
from typing import Any

from .pipeline import Pipeline, Stage
from .stage0_raw import CobolRawSource
from .stage1_lines import CobolLines
from .stage2_norm import CobolNormSource
from .stage3_tokens import CobolTokens

STAGE_ARGS = {arg: stage for stage in Stage for arg in (str(stage.value), stage.label)}
"""Valores aceitos por `--stage` (número ou nome do estágio)."""


def run(
    raw: CobolRawSource, stage: Stage, *, include_debug: bool = False, include_other: bool = True
) -> int:
    """Executa o pipeline até `stage`, imprime a saída do estágio e os diagnósticos.

    Retorna o código de saída: 1 se algum diagnóstico foi emitido, senão 0.
    """
    pipeline = Pipeline(raw, include_debug=include_debug, include_other=include_other)
    match stage:
        case Stage.RAW:
            sys.stdout.write(raw.text)
        case Stage.LINES:
            dump_lines(pipeline.lines)
        case Stage.NORM:
            dump_norm(pipeline.norm)
        case Stage.TOKENS:
            dump_tokens(pipeline.tokens)

    for diagnostic in pipeline.diagnostics:
        print(diagnostic.format(raw), file=sys.stderr)

    return 1 if pipeline.diagnostics else 0


def dump_lines(lines: CobolLines) -> None:
    """Imprime as linhas físicas classificadas, uma por linha."""
    for line in lines:
        body = lines.raw.slice(line.span.body).rstrip(" ")
        indicator = lines.raw.slice(line.span.indicator).rstrip(" ")
        print(f"{line.number:>8} {line.kind.name:<12} {indicator:>1}|{body}")


def dump_norm(norm: CobolNormSource) -> None:
    """Imprime as linhas lógicas normalizadas com o intervalo de linhas físicas de origem."""
    for offset, text in norm.iter_logical_lines():
        start = norm.to_raw_position(offset)
        end = norm.to_raw_position(offset + max(len(text) - 1, 0))
        lines_fmt = f"{start.line}" if start.line == end.line else f"{start.line}-{end.line}"
        print(f"{lines_fmt:>11} |{text}")


def dump_tokens(tokens: CobolTokens) -> None:
    """Imprime os tokens, um por linha, com a posição crua do início de cada um."""
    for token in tokens:
        start = tokens.to_raw_position(token)
        # Comentários podem ocupar várias linhas lógicas
        text = token.text.replace("\n", "\\n")
        print(f"{start!s:>11} {token.kind.name:<20} {text}")


class _ArgparseFormatter(argparse.HelpFormatter):
    """Formatter argparse traduzido para o português.

    Adiciona valor padrão após textos de ajuda de argumentos.
    """

    def _format_usage(self, *args: Any, **kwargs: Any) -> str:
        """Traduz e simplifica a string de uso."""
        t = self._theme  # ty: ignore[unresolved-attribute]
        return f"{t.usage}Uso" + super()._format_usage(*args, **kwargs).removeprefix(
            f"{t.usage}usage"
        )

    def _fill_text(self, text: str, width: int, indent: str) -> str:
        """Formata descrição como docstring sem fazer wrap."""
        del width  # Não usado
        return textwrap.indent(inspect.cleandoc(text), indent)

    def _split_lines(self, text: str, width: int) -> list[str]:
        """Faz wrap de help text."""
        del width  # Não usado
        return textwrap.wrap(inspect.cleandoc(text), 70, break_on_hyphens=False)

    def _get_help_string(self, action: argparse.Action) -> str:
        """Adiciona o valor padrão no fim do texto de help."""
        if action.help is None:
            action.help = ""
        else:
            # Remove espaços gerados por strings multiline (""")
            action.help = action.help.strip()

        if (
            "%(default)" not in action.help
            and action.default is not argparse.SUPPRESS
            and action.default is not None
            and not action.required
        ) and (action.option_strings or action.nargs in (argparse.OPTIONAL, argparse.ZERO_OR_MORE)):
            action.help += " (Padrão: %(default)r)"

        return action.help

    def start_section(self, heading: str | None) -> None:
        """Traduz nomes de seções."""
        if heading == "positional arguments":
            heading = "Argumentos posicionais"
        elif heading == "options":
            heading = "Opções"
        super().start_section(heading)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Analisador léxico de programas COBOL em formato fixo.",
        formatter_class=_ArgparseFormatter,
        add_help=False,
    )
    parser.add_argument("--help", "-h", action="help", help="Mostra essa mensagem de ajuda.")
    parser.add_argument(
        "path",
        type=Path,
        nargs="?",
        help="""
        Caminho para o programa COBOL. Se não for dado, lê o conteúdo do programa direto de
        stdin.
        """,
    )
    parser.add_argument(
        "--stage",
        choices=STAGE_ARGS,
        default=Stage.TOKENS.label,
        help="""
        Imprime a saída do estágio selecionado, sem avançar para os próximos (número ou nome
        do estágio).
        """,
    )
    parser.add_argument(
        "--include-debug",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Trata linhas de debug (indicador 'D') como código em vez de ignorá-las.",
    )
    parser.add_argument(
        "--include-other",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="""
        Trata linhas com indicadores desconhecidos (por exemplo, marcadores de opção
        do EXEC85: Y, P, C, S, X) como código em vez de ignorá-las.
        """,
    )
    args = parser.parse_args()

    if args.path is None:
        raw = CobolRawSource("<stdin>", sys.stdin.buffer.read().decode(encoding="utf-8"))
    else:
        raw = CobolRawSource(str(args.path), args.path.read_text(newline="", encoding="utf-8"))

    return run(
        raw,
        STAGE_ARGS[args.stage],
        include_debug=args.include_debug,
        include_other=args.include_other,
    )


if __name__ == "__main__":
    sys.exit(main())
