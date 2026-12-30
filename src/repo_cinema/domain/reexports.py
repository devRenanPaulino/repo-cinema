"""Que arquivo define cada nome que um arquivo de repasse oferece.

Vale para "export ... from", "export" do Dart, "from .x import *" e "pub use".
"""

from collections import defaultdict, deque
from collections.abc import Callable

# quantos arquivos um repasse percorre, e até que distância
MAX_BARREL = 500
MAX_DEPTH = 10
# nomes por repasse, e somando todos: um repositório forjado não esgota a memória
MAX_NAMES = 20_000
MAX_CACHED = 1_000_000

# (o que o arquivo define, {nome oferecido: (origem, nome lá)}, origens com "*")
Module = tuple[set[str], dict[str, tuple[str, str]], list[str]]


class Exports:
    """Monta uma vez, por arquivo, o índice "nome -> arquivo que define"."""

    def __init__(self, module_of: Callable[[str], Module | None]) -> None:
        self._module_of = module_of
        self._cache: dict[str, dict[str, str]] = {}
        self._cached = 0

    def of(self, path: str) -> dict[str, str]:
        if path not in self._cache:
            if self._cached >= MAX_CACHED:
                return {}
            self._cache[path] = self._build(path)
            self._cached += len(self._cache[path]) + 1
        return self._cache[path]

    def _build(self, root: str) -> dict[str, str]:
        found: dict[str, str] = {}
        # quando não se chega à definição, vale a origem citada no repasse
        written: dict[str, str] = {}
        # em largura: o resultado não depende da ordem em que se pergunta
        queue: deque = deque([(root, None, 0)])
        seen: set = set()
        # arquivos já na fila para dar tudo: não precisam entrar de novo
        queued = {root}
        visits = 0

        while queue and visits < MAX_BARREL and len(found) < MAX_NAMES:
            # wanted: None quer tudo; senão {nome aqui: nomes com que sai no topo}
            path, wanted, depth = queue.popleft()
            key = (path, None if wanted is None else frozenset(wanted))
            if key in seen or (path, None) in seen:
                continue
            seen.add(key)
            module = self._module_of(path)
            if module is None:
                continue
            visits += 1
            declared, named, stars = module

            for name in declared if wanted is None else declared & wanted.keys():
                for exposed in [name] if wanted is None else wanted[name]:
                    found.setdefault(exposed, path)
            if depth >= MAX_DEPTH:
                continue

            origins: dict[str, dict[str, list[str]]] = defaultdict(
                lambda: defaultdict(list)
            )
            for name in named if wanted is None else named.keys() & wanted.keys():
                if name in declared:
                    continue
                target, original = named[name]
                for exposed in [name] if wanted is None else wanted[name]:
                    origins[target][original].append(exposed)
                    written.setdefault(exposed, target)
            queue.extend((t, names, depth + 1) for t, names in origins.items())

            rest = wanted
            if wanted is not None:
                rest = {
                    k: v
                    for k, v in wanted.items()
                    if k not in declared and k not in named
                }
            if rest is None:
                new = [t for t in stars[:MAX_BARREL] if t not in queued]
                queued.update(new)
                queue.extend((t, None, depth + 1) for t in new)
            elif rest:
                queue.extend((t, rest, depth + 1) for t in stars[:MAX_BARREL])

        for name, target in written.items():
            found.setdefault(name, target)
        return found
