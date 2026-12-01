# Estilo de código

Convenções opinionadas sobre práticas que tornam o código mais legível, eficiente ou fácil de
manter.

## Nomenclatura de identificadores (variáveis, funções, classes)

### Funções começam com verbo

Funções e métodos são nomeados pelo que fazem: `group_lines`, `find_segment`, `add_raw`. Verbos
descritivos enriquecem a documentação de uma função. Propriedades e campos são lidos como dados
(substantivos): `norm_length`, `raw`, `is_comment_like`.

Prefixos idiomáticos do Python são exceções, por exemplo:

- `from_*`: para classmethods (`from_raw`, `from_lines`).
- `to_*`: conversões (`to_raw_offset`, `to_raw_spans`).
- `iter_*`: função com yield (`iter_logical_lines`).
- `is_*`, `has_*`, `starts_*`: predicados (`starts_in_area_a`).

Funções podem ter prefixos compartilhados antes dos verbos, como em C (`pthread_mutex_lock`,
`pthread_mutex_unlock`). Um exemplo no projeto é `parser_init`.

Ruim:

``` py
def newline_offset(raw, line): ...
```

Bom:

``` py
def find_newline_offset(raw, line): ...
```

### Nomes relacionados compartilham o prefixo

A parte comum vem primeiro e o que distingue os nomes vem depois. Assim, os nomes ficam agrupados na
leitura, alinhados, e melhor encontrados no autocomplete ou grep.

Ruim:

``` py
start_norm, end_norm, start_raw, end_raw
lstrip, rstrip
```

Bom:

``` py
norm_start, norm_end, raw_start, raw_end
strip_start, strip_end
```

### Tamanho proporcional ao escopo

> Use descriptive names for globals, short names for locals.
>
> --- Kernighan & Pike, The Practice of Programming

O nome deve ser tão curto quanto possível sem perder clareza, e o tamanho aceitável cresce com o
escopo. Nomes de uma letra só servem para escopos minúsculos (`i` num loop de uma linha, `c` para um
caractere, `e` para uma exceção). Nomes que atravessam funções ou módulos precisam dizer o que são,
mas sem repetir o que o contexto (classe, módulo, tipo) já diz.

Ruim:

``` py
i
offset_of_character_in_norm_source
```

Bom:

``` py
norm_start
```

### Referências

- [Swift API Design Guidelines](https://www.swift.org/documentation/api-design-guidelines)
- Kerninghan & Pike, *The Practice of Programming*, capítulo 1.
- Steve McConnell, *Code Complete*, capítulos 7 e 11.
- [Andrew Gerrand, *What's in a name*](https://go.dev/talks/2014/names.slide)

## Docstrings

A documentação é a interface do código, como os headers em C: quem usa um módulo deve conseguir
usá-lo lendo só as assinaturas e as docstrings, sem ler a implementação. O script
`scripts/apidoc.py` mostra essa interface no formato de um stub:

``` sh
uv run scripts/apidoc.py cobolinho.stage2_norm
uv run scripts/apidoc.py cobolinho.stage2_norm.CobolNormSource.to_raw_spans
```

Todo módulo, classe, função, método e propriedade públicos têm docstring. Se a documentação for
suficiente para usar algo corretamente, isso é um defeito da documentação.

### Docstrings de atributos

Campos de dataclass, constantes de módulo e membros de enum são documentados com uma string literal
logo após a atribuição. O `help()` padrão não mostra docstrings de atributos, mas o `apidoc`,
editores e ferramentas de documentação a leem do código.

Ruim:

``` py
@dataclass
class Span:
    start: int  # offset inicial
    end: int  # offset final, exclusivo
```

Bom:

``` py
@dataclass
class Span:
    start: int
    """Offset inicial."""

    end: int
    """Offset final, exclusivo."""
```

Um comentário serve a quem lê o código; uma docstring de atributo serve a quem usa a API. A
descrição geral de vários campos, como invariantes entre eles, continua na docstring da classe.

`uv run scripts/apidoc.py --missing cobolinho` lista os itens públicos sem docstring e termina com 1
se houver algum.

## Levantamento de exceções

Sempre salve a exceção em uma variável antes de levantá-la, para que o traceback não mostre o texto
da exceção mais de uma vez.

Ruim:

``` py
raise ValueError()
```

Bom:

``` py
e = ValueError()
raise e
```
