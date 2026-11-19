"""Mostra a API pública de um módulo, classe ou membro no formato de um stub com docstrings.

Alternativa enxuta ao `help()`: lista apenas nomes públicos definidos no próprio módulo,
com assinaturas e docstrings, e omite os métodos gerados por `dataclass` e os herdados. Lê do
código fonte as docstrings de atributos (a string literal logo após a atribuição de um campo ou
constante), que não existem em tempo de execução.

Uso:

    uv run scripts/apidoc.py cobolinho.stage2_norm
    uv run scripts/apidoc.py cobolinho.stage2_norm.CobolNormSource.to_raw_spans
    uv run scripts/apidoc.py --missing cobolinho
"""

import argparse
import ast
import dataclasses
import enum
import functools
import importlib
import importlib.util
import inspect
import pkgutil
import sys
import textwrap
import types
from annotationlib import Format, get_annotations
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any, TypeAliasType

INDENT = "    "
"""Indentação de cada nível do stub."""

MISSING_MARK = "# sem docstring"
"""Comentário que marca um item público sem docstring."""

MAX_VALUE_REPR = 60
"""Tamanho máximo do `repr` de uma constante para que o valor seja mostrado."""

MAX_LINE_LENGTH = 100
"""Tamanho de linha a partir do qual uma assinatura é quebrada, um parâmetro por linha."""

DECORATED_TYPES = (property, functools.cached_property, classmethod, staticmethod)
"""Descritores mostrados no stub com o decorador correspondente (`@property` etc.)."""

HIDDEN_DUNDERS = frozenset({"__annotate__", "__annotate_func__", "__post_init__"})
"""Nomes especiais escritos (ou compilados) no módulo que são detalhe de implementação."""


@dataclass(slots=True, frozen=True)
class Item:
    """Item público encontrado na API: nome qualificado e se tem docstring."""

    name: str
    """Nome qualificado com o módulo (`pacote.modulo.Classe.membro`)."""

    has_doc: bool
    """Se o item tem docstring."""


def resolve(target: str) -> tuple[types.ModuleType, Any, Any]:
    """Resolve `target` em `(módulo, dono, objeto)`.

    `target` é um caminho com pontos (ou `modulo:Classe.membro`). O dono é o objeto que contém o
    objeto final (o próprio módulo, ou a classe de um membro). Membros de classe são buscados no
    `__dict__` da classe para preservar `property`, `classmethod` e `staticmethod`.
    """
    module_path, _, attr_path = target.partition(":")
    parts = module_path.split(".")
    module = None
    for i in range(len(parts), 0, -1):
        try:
            module = importlib.import_module(".".join(parts[:i]))
        except ModuleNotFoundError:
            continue
        attr_parts = parts[i:]
        break
    if module is None:
        e = SystemExit(f"apidoc: módulo não encontrado: {target}")
        raise e
    if attr_path:
        attr_parts = [*attr_parts, *attr_path.split(".")]

    owner: Any = module
    obj: Any = module
    for part in attr_parts:
        owner = obj
        namespace = vars(obj) if isinstance(obj, type) else None
        if namespace is not None and part in namespace:
            obj = namespace[part]
        elif hasattr(obj, part):
            obj = getattr(obj, part)
        else:
            e = SystemExit(f"apidoc: nome não encontrado: {part} em {target}")
            raise e
    return module, owner, obj


@functools.cache
def find_attribute_docs(module: types.ModuleType) -> dict[str, str]:
    """Docstrings de atributos do módulo, indexadas pelo nome qualificado sem o módulo.

    Uma docstring de atributo é uma string literal logo após uma atribuição, no corpo do módulo
    ou de uma classe (`Classe.campo`).
    """
    try:
        source = inspect.getsource(module)
    except OSError, TypeError:
        return {}
    docs: dict[str, str] = {}

    def visit(body: list[ast.stmt], prefix: str) -> None:
        for stmt, next_stmt in zip(body, [*body[1:], None]):
            if isinstance(stmt, ast.ClassDef):
                visit(stmt.body, f"{prefix}{stmt.name}.")
                continue
            names = find_assigned_names(stmt)
            if not names or not isinstance(next_stmt, ast.Expr):
                continue
            value = next_stmt.value
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                for name in names:
                    docs[prefix + name] = inspect.cleandoc(value.value)

    visit(ast.parse(source).body, "")
    return docs


def find_assigned_names(stmt: ast.stmt) -> list[str]:
    """Nomes simples atribuídos por `stmt` (atribuição, atribuição anotada ou `type`)."""
    match stmt:
        case ast.Assign(targets=targets):
            return [t.id for t in targets if isinstance(t, ast.Name)]
        case ast.AnnAssign(target=ast.Name(id=name)):
            return [name]
        case ast.TypeAlias(name=ast.Name(id=name)):
            return [name]
    return []


@functools.cache
def find_module_assigned_names(module: types.ModuleType) -> frozenset[str]:
    """Nomes atribuídos no nível superior do módulo (constantes e aliases, não importações)."""
    try:
        source = inspect.getsource(module)
    except OSError, TypeError:
        return frozenset()
    return frozenset(name for stmt in ast.parse(source).body for name in find_assigned_names(stmt))


def is_public(name: str) -> bool:
    """Se `name` é público (não começa com `_`)."""
    return not name.startswith("_")


def is_dunder(name: str) -> bool:
    """Se `name` é um nome especial (`__nome__`)."""
    return name.startswith("__") and name.endswith("__") and len(name) > 4


def get_own_doc(obj: Any) -> str | None:
    """Docstring escrita para o próprio `obj`, sem herança nem a gerada por `dataclass`."""
    if isinstance(obj, type):
        doc = vars(obj).get("__doc__")
        if dataclasses.is_dataclass(obj) and doc and doc.startswith(f"{obj.__name__}("):
            return None
    else:
        doc = getattr(obj, "__doc__", None)
    if not isinstance(doc, str) or not doc.strip():
        return None
    return inspect.cleandoc(doc)


def unwrap_callable(obj: Any) -> Callable[..., Any] | None:
    """Função por trás de um método, `classmethod`, `staticmethod` ou `cached_property`.

    Objetos que embrulham uma função com `functools.wraps` (como os de `functools.cache`) não são
    funções, mas copiam a docstring e expõem `__wrapped__`, de onde vem a assinatura; são
    devolvidos como estão.
    """
    if isinstance(obj, (classmethod, staticmethod)):
        return obj.__func__
    if isinstance(obj, functools.cached_property):
        return obj.func
    if isinstance(obj, property):
        return obj.fget
    if inspect.isfunction(obj) or inspect.ismethod(obj):
        return obj
    if callable(obj) and hasattr(obj, "__wrapped__"):
        return obj
    return None


def is_defined_in(func: Callable[..., Any], module: types.ModuleType) -> bool:
    """Se `func` foi escrita no arquivo de `module` (e não gerada, como os métodos de `dataclass`)."""
    code = getattr(inspect.unwrap(func), "__code__", None)
    return code is not None and code.co_filename == getattr(module, "__file__", None)


class SourceText(str):
    """Texto de código cujo `repr` é o próprio texto (anotações sem aspas nas assinaturas)."""

    def __repr__(self) -> str:
        """O próprio texto, sem aspas."""
        return str(self)


def format_def(name: str, func: Callable[..., Any], indent: str, suffix: str) -> list[str]:
    """Linhas de `def nome(...)` com as anotações como escritas no código.

    Se a linha passar de `MAX_LINE_LENGTH`, quebra com um parâmetro por linha.
    """
    try:
        signature = inspect.signature(func, annotation_format=Format.STRING)
    except ValueError, TypeError:
        return [f"{indent}def {name}(...){suffix}"]

    def unquote(annotation: Any) -> Any:
        return SourceText(annotation) if isinstance(annotation, str) else annotation

    signature = signature.replace(
        parameters=[
            p.replace(annotation=unquote(p.annotation)) for p in signature.parameters.values()
        ],
        return_annotation=unquote(signature.return_annotation),
    )
    line = f"{indent}def {name}{signature}{suffix}"
    if len(line) <= MAX_LINE_LENGTH:
        return [line]

    # Separa os parâmetros como o `str(Signature)` faz, mas um por linha.
    params: list[str] = []
    kinds = inspect.Parameter
    previous = None
    for param in signature.parameters.values():
        if previous == kinds.POSITIONAL_ONLY and param.kind != kinds.POSITIONAL_ONLY:
            params.append("/")
        if param.kind == kinds.KEYWORD_ONLY and previous not in (
            kinds.KEYWORD_ONLY,
            kinds.VAR_POSITIONAL,
        ):
            params.append("*")
        params.append(str(param))
        previous = param.kind
    if previous == kinds.POSITIONAL_ONLY:
        params.append("/")
    returns = signature.return_annotation
    arrow = "" if returns is inspect.Signature.empty else f" -> {inspect.formatannotation(returns)}"
    return [
        f"{indent}def {name}(",
        *(f"{indent}{INDENT}{param}," for param in params),
        f"{indent}){arrow}{suffix}",
    ]


def format_doc(doc: str | None, indent: str) -> list[str]:
    """Linhas de uma docstring entre aspas triplas, ou o marcador de ausência."""
    if doc is None:
        return [indent + MISSING_MARK]
    first, _, rest = doc.partition("\n")
    if not rest:
        return [f'{indent}"""{first}"""']
    body = textwrap.indent(rest, indent).splitlines()
    return [f'{indent}"""{first}', *(line.rstrip() for line in body), f'{indent}"""']


def format_value(value: Any) -> str:
    """`repr` do valor se for curto, senão reticências."""
    text = repr(value)
    return text if len(text) <= MAX_VALUE_REPR and "\n" not in text else "..."


def format_base(base: type, module: types.ModuleType) -> str:
    """Nome de uma classe base, qualificado pelo módulo se vier de outro módulo."""
    if base.__module__ in (module.__name__, "builtins"):
        return base.__qualname__
    return f"{base.__module__}.{base.__qualname__}"


def format_dataclass_decorator(cls: type) -> str:
    """Decorador `@dataclass(...)` com as opções que diferem do padrão."""
    params = vars(cls)["__dataclass_params__"]
    options = [
        f"{option}={value}"
        for option, default in (("eq", True), ("order", False), ("frozen", False))
        if (value := getattr(params, option)) != default
    ]
    if getattr(params, "kw_only", False):
        options.append("kw_only=True")
    if "__slots__" in vars(cls):
        options.append("slots=True")
    return f"@dataclass({', '.join(options)})" if options else "@dataclass"


def format_field(field: dataclasses.Field[Any], annotations: dict[str, Any]) -> str:
    """Linha de declaração de um campo de dataclass, com valor padrão quando houver."""
    line = f"{field.name}: {annotations.get(field.name, '?')}"
    if field.default is not dataclasses.MISSING:
        line += f" = {format_value(field.default)}"
    elif field.default_factory is not dataclasses.MISSING:
        factory = getattr(field.default_factory, "__qualname__", repr(field.default_factory))
        line += f" = {factory}()"
    if not field.init:
        line += "  # fora do __init__"
    return line


def iter_module_names(module: types.ModuleType) -> Iterator[str]:
    """Nomes públicos definidos no módulo, na ordem de definição (ou de `__all__`)."""
    names = getattr(module, "__all__", None)
    if names is not None:
        yield from names
        return
    assigned = find_module_assigned_names(module)
    for name, obj in list(vars(module).items()):
        if not is_public(name) or isinstance(obj, types.ModuleType):
            continue
        defined_here = getattr(obj, "__module__", None) == module.__name__
        if name in assigned or (defined_here and (isinstance(obj, type) or callable(obj))):
            yield name


def iter_submodules(module: types.ModuleType) -> Iterator[tuple[str, str | None]]:
    """Submódulos públicos de um pacote com a docstring, lida do código sem importá-los."""
    for info in pkgutil.iter_modules(getattr(module, "__path__", [])):
        if not is_public(info.name):
            continue
        spec = importlib.util.find_spec(f"{module.__name__}.{info.name}")
        doc = None
        if spec is not None and spec.origin and spec.origin.endswith(".py"):
            with open(spec.origin, encoding="utf-8") as file:
                doc = ast.get_docstring(ast.parse(file.read()))
        yield info.name, doc


class Renderer:
    """Monta as linhas do stub e registra os itens públicos encontrados."""

    def __init__(self, module: types.ModuleType) -> None:
        """Prepara a renderização de itens do `module`."""
        self.module = module
        self.attribute_docs = find_attribute_docs(module)
        self.lines: list[str] = []
        self.items: list[Item] = []

    def add_item(self, qualname: str, doc: str | None) -> None:
        """Registra um item público com o nome qualificado sem o módulo."""
        self.items.append(Item(f"{self.module.__name__}.{qualname}", doc is not None))

    def render_module(self) -> None:
        """Renderiza a docstring do módulo, seus submódulos e seus nomes públicos."""
        doc = get_own_doc(self.module)
        self.items.append(Item(self.module.__name__, doc is not None))
        self.lines.append(f"# módulo {self.module.__name__}")
        self.lines.extend(format_doc(doc, ""))
        submodules = list(iter_submodules(self.module))
        if submodules:
            self.lines.append("")
            self.lines.append("# submódulos")
            for name, subdoc in submodules:
                summary = subdoc.splitlines()[0] if subdoc else MISSING_MARK.removeprefix("# ")
                self.lines.append(f"#   {name}: {summary}")
        for name in iter_module_names(self.module):
            self.lines.append("")
            self.render_member(self.module, name, getattr(self.module, name), "", "")

    def render_member(self, owner: Any, name: str, obj: Any, prefix: str, indent: str) -> None:
        """Renderiza um membro de módulo ou de classe; `prefix` é o nome qualificado do dono."""
        qualname = prefix + name
        if isinstance(obj, type):
            self.render_class(obj, qualname, indent)
            return
        if isinstance(owner, type) and issubclass(owner, enum.Enum) and isinstance(obj, owner):
            doc = self.attribute_docs.get(qualname)
            self.add_item(qualname, doc)
            self.lines.append(f"{indent}{name} = {format_value(obj.value)}")
            self.lines.extend(format_doc(doc, indent))
            return
        func = unwrap_callable(obj)
        if func is None:
            self.render_attribute(owner, name, obj, qualname, indent)
            return

        doc = get_own_doc(func)
        self.add_item(qualname, doc)
        if isinstance(obj, DECORATED_TYPES):
            self.lines.append(f"{indent}@{type(obj).__name__}")
        if doc is None:
            self.lines.extend(format_def(name, func, indent, f": ...  {MISSING_MARK}"))
            return
        self.lines.extend(format_def(name, func, indent, ":"))
        self.lines.extend(format_doc(doc, indent + INDENT))

    def render_attribute(self, owner: Any, name: str, obj: Any, qualname: str, indent: str) -> None:
        """Renderiza uma constante de módulo ou atributo de classe com sua docstring de atributo."""
        annotations = get_annotations(owner, format=Format.STRING)
        annotation = annotations.get(name, type(obj).__name__)
        doc = self.attribute_docs.get(qualname)
        self.add_item(qualname, doc)
        if isinstance(obj, TypeAliasType):
            self.lines.append(f"{indent}type {name} = {obj.__value__!r}")
        else:
            self.lines.append(f"{indent}{name}: {annotation} = {format_value(obj)}")
        self.lines.extend(format_doc(doc, indent))

    def render_class(self, cls: type, qualname: str, indent: str) -> None:
        """Renderiza uma classe: decorador, bases, docstring, campos e membros públicos."""
        doc = get_own_doc(cls)
        self.add_item(qualname, doc)
        if dataclasses.is_dataclass(cls):
            self.lines.append(indent + format_dataclass_decorator(cls))
        bases = [format_base(b, self.module) for b in cls.__bases__ if b is not object]
        header = f"class {cls.__name__}({', '.join(bases)}):" if bases else f"class {cls.__name__}:"
        self.lines.append(indent + header)
        member_indent = indent + INDENT
        self.lines.extend(format_doc(doc, member_indent))

        field_names: set[str] = set()
        if dataclasses.is_dataclass(cls):
            annotations = get_annotations(cls, format=Format.STRING)
            fields = dataclasses.fields(cls)
            if fields:
                self.lines.append("")
            for field in fields:
                field_names.add(field.name)
                if not is_public(field.name):
                    continue
                field_qualname = f"{qualname}.{field.name}"
                field_doc = self.attribute_docs.get(field_qualname)
                self.add_item(field_qualname, field_doc)
                self.lines.append(member_indent + format_field(field, annotations))
                if field_doc is not None:
                    self.lines.extend(format_doc(field_doc, member_indent))
        else:
            init = vars(cls).get("__init__")
            if init is not None and is_defined_in(init, self.module):
                self.lines.append("")
                self.render_member(cls, "__init__", init, f"{qualname}.", member_indent)

        if issubclass(cls, enum.Enum):
            for name, member in cls.__members__.items():
                field_names.add(name)
                self.lines.append("")
                self.render_member(cls, name, member, f"{qualname}.", member_indent)

        for name, obj in vars(cls).items():
            if name in field_names or name == "__init__" or not self.is_listed_member(name, obj):
                continue
            self.lines.append("")
            self.render_member(cls, name, obj, f"{qualname}.", member_indent)

    def is_listed_member(self, name: str, obj: Any) -> bool:
        """Se um membro de classe aparece no stub.

        Nomes públicos aparecem, exceto descritores de `__slots__`. Nomes especiais aparecem só se
        forem métodos escritos no módulo (não os gerados por `dataclass` ou `enum`).
        """
        if isinstance(obj, types.MemberDescriptorType):
            return False
        if is_public(name):
            return True
        if is_dunder(name) and name not in HIDDEN_DUNDERS:
            func = unwrap_callable(obj)
            return func is not None and is_defined_in(func, self.module)
        return False


def render(target: str) -> Renderer:
    """Renderiza o alvo (módulo, classe ou membro) e devolve o `Renderer` com linhas e itens."""
    module, owner, obj = resolve(target)
    renderer = Renderer(module)
    if obj is module:
        renderer.render_module()
        return renderer
    prefix = owner.__qualname__ + "." if isinstance(owner, type) else ""
    name = target.replace(":", ".").rsplit(".", 1)[-1]
    renderer.render_member(owner, name, obj, prefix, "")
    return renderer


def iter_package_modules(module: types.ModuleType) -> Iterator[types.ModuleType]:
    """O módulo e, se for pacote, todos os submódulos públicos, recursivamente."""
    yield module
    for info in pkgutil.iter_modules(getattr(module, "__path__", [])):
        if is_public(info.name) or info.name == "__main__":
            submodule = importlib.import_module(f"{module.__name__}.{info.name}")
            yield from iter_package_modules(submodule)


def find_missing(target: str) -> list[str]:
    """Nomes qualificados dos itens públicos sem docstring no alvo (pacotes recursivamente)."""
    module, _, obj = resolve(target)
    if obj is not module:
        return [item.name for item in render(target).items if not item.has_doc]
    missing = []
    for submodule in iter_package_modules(module):
        renderer = Renderer(submodule)
        renderer.render_module()
        missing.extend(item.name for item in renderer.items if not item.has_doc)
    return missing


def main(argv: list[str] | None = None) -> int:
    """Ponto de entrada da linha de comando; retorna o código de saída."""
    parser = argparse.ArgumentParser(
        prog="apidoc", description="Mostra a API pública como um stub com docstrings."
    )
    parser.add_argument(
        "targets", nargs="+", metavar="alvo", help="módulo, classe ou membro (com pontos)"
    )
    parser.add_argument(
        "--missing",
        action="store_true",
        help="lista só os itens públicos sem docstring e sai com 1 se houver algum",
    )
    args = parser.parse_args(argv)

    if args.missing:
        missing = [name for target in args.targets for name in find_missing(target)]
        for name in missing:
            print(name)
        return 1 if missing else 0

    for i, target in enumerate(args.targets):
        if i:
            print()
        print("\n".join(render(target).lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
