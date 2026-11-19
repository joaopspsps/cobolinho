"""Testes do visualizador de API `scripts/apidoc.py`."""

import importlib.util
import sys
import textwrap
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT_PATH = Path(__file__).parent.parent / "scripts" / "apidoc.py"

SAMPLE_SOURCE = '''
"""Módulo de exemplo."""

import enum
import functools
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

LIMIT = 10
"""Limite de exemplo."""

UNDOCUMENTED = "x"


class Color(enum.Enum):
    """Cor."""

    RED = 1
    """Vermelho."""

    BLUE = 2


@dataclass(slots=True, frozen=True)
class Point:
    """Ponto."""

    x: int
    """Abscissa."""

    y: int = 0
    tags: list[str] = field(default_factory=list)
    _cache: int = field(default=0, init=False)

    def __post_init__(self) -> None:
        """Detalhe de implementação."""

    def __len__(self) -> int:
        return 2

    @property
    def norm(self) -> int:
        """Norma L1."""
        return abs(self.x) + abs(self.y)

    @classmethod
    def from_pair(cls, pair: tuple[int, int]) -> "Point":
        """Cria a partir de um par."""
        return cls(*pair)

    def _private(self) -> None:
        """Não aparece."""


@dataclass
class Bare:
    value: int


class Plain:
    """Classe comum."""

    def __init__(self, name: str) -> None:
        """Cria com um nome."""
        self.name = name

    @cached_property
    def upper(self) -> str:
        return self.name.upper()


def long_function(
    first_argument: int, second_argument: str, /, third_argument: float, *, fourth: bool = False
) -> None:
    """Função com assinatura longa."""


@functools.cache
def cached(key: str) -> int:
    """Função com cache."""
    return len(key)


@functools.cache
def cached_undocumented() -> None:
    pass

def _helper() -> None:
    pass
'''


@pytest.fixture(scope="module")
def apidoc() -> ModuleType:
    """O script `apidoc.py` carregado como módulo."""
    spec = importlib.util.spec_from_file_location("apidoc", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def sample(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """Nome de um módulo de exemplo importável, escrito em `tmp_path`."""
    (tmp_path / "apidoc_sample.py").write_text(textwrap.dedent(SAMPLE_SOURCE), encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    yield "apidoc_sample"
    sys.modules.pop("apidoc_sample", None)


def render(apidoc: ModuleType, target: str) -> str:
    return "\n".join(apidoc.render(target).lines)


def test_module_docstring_and_constants(apidoc: ModuleType, sample: str) -> None:
    text = render(apidoc, sample)
    assert text.startswith('# módulo apidoc_sample\n"""Módulo de exemplo."""')
    assert 'LIMIT: int = 10\n"""Limite de exemplo."""' in text
    assert "UNDOCUMENTED: str = 'x'\n# sem docstring" in text


def test_module_hides_imports_and_private_names(apidoc: ModuleType, sample: str) -> None:
    text = render(apidoc, sample)
    assert "Path" not in text
    assert "cached_property\n" not in text.replace("@cached_property\n", "")
    assert "_helper" not in text


def test_enum_members_with_attribute_docs(apidoc: ModuleType, sample: str) -> None:
    text = render(apidoc, f"{sample}.Color")
    assert text.startswith('class Color(enum.Enum):\n    """Cor."""')
    assert '    RED = 1\n    """Vermelho."""' in text
    assert "    BLUE = 2\n    # sem docstring" in text


def test_dataclass_fields_and_decorator(apidoc: ModuleType, sample: str) -> None:
    text = render(apidoc, f"{sample}.Point")
    assert text.startswith("@dataclass(frozen=True, slots=True)\nclass Point:")
    assert '    x: int\n    """Abscissa."""' in text
    assert "    y: int = 0\n" in text
    assert "    tags: list[str] = list()\n" in text
    assert "_cache" not in text


def test_dataclass_hides_generated_and_private_members(apidoc: ModuleType, sample: str) -> None:
    text = render(apidoc, f"{sample}.Point")
    for name in ("__eq__", "__repr__", "__setattr__", "__annotate", "__post_init__", "_private"):
        assert name not in text
    assert "    def __len__(self) -> int: ...  # sem docstring" in text


def test_property_and_classmethod(apidoc: ModuleType, sample: str) -> None:
    text = render(apidoc, f"{sample}.Point")
    assert '    @property\n    def norm(self) -> int:\n        """Norma L1."""' in text
    assert "    @classmethod\n    def from_pair(cls, pair: tuple[int, int]) -> Point:" in text


def test_dataclass_without_docstring_is_missing(apidoc: ModuleType, sample: str) -> None:
    text = render(apidoc, f"{sample}.Bare")
    assert text == "@dataclass\nclass Bare:\n    # sem docstring\n\n    value: int"


def test_plain_class_init_and_cached_property(apidoc: ModuleType, sample: str) -> None:
    text = render(apidoc, f"{sample}.Plain")
    assert '    def __init__(self, name: str) -> None:\n        """Cria com um nome."""' in text
    assert "    @cached_property\n    def upper(self) -> str: ...  # sem docstring" in text


def test_long_signature_is_wrapped(apidoc: ModuleType, sample: str) -> None:
    text = render(apidoc, f"{sample}.long_function")
    assert text == textwrap.dedent('''\
        def long_function(
            first_argument: int,
            second_argument: str,
            /,
            third_argument: float,
            *,
            fourth: bool = False,
        ) -> None:
            """Função com assinatura longa."""''')


def test_wrapped_function_is_rendered_as_function(apidoc: ModuleType, sample: str) -> None:
    text = render(apidoc, sample)
    assert 'def cached(key: str) -> int:\n    """Função com cache."""' in text
    assert "def cached_undocumented() -> None: ...  # sem docstring" in text


def test_member_target_with_colon(apidoc: ModuleType, sample: str) -> None:
    text = render(apidoc, f"{sample}:Point.norm")
    assert text.startswith("@property\ndef norm(self) -> int:")


def test_unknown_target_exits(apidoc: ModuleType, sample: str) -> None:
    with pytest.raises(SystemExit, match="nome não encontrado"):
        apidoc.render(f"{sample}.Nope")


def test_missing_lists_undocumented_items(apidoc: ModuleType, sample: str) -> None:
    assert apidoc.find_missing(sample) == [
        f"{sample}.UNDOCUMENTED",
        f"{sample}.Color.BLUE",
        f"{sample}.Point.y",
        f"{sample}.Point.tags",
        f"{sample}.Point.__len__",
        f"{sample}.Bare",
        f"{sample}.Bare.value",
        f"{sample}.Plain.upper",
        f"{sample}.cached_undocumented",
    ]


def test_main_exit_code(
    apidoc: ModuleType, sample: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert apidoc.main(["--missing", f"{sample}.Color.RED"]) == 0
    assert apidoc.main(["--missing", f"{sample}.Color"]) == 1
    assert capsys.readouterr().out.splitlines()[-1] == f"{sample}.Color.BLUE"


def test_renders_whole_project(apidoc: ModuleType) -> None:
    for module in apidoc.iter_package_modules(importlib.import_module("cobolinho")):
        assert apidoc.render(module.__name__).lines
