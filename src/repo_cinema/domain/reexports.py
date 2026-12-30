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
        seen: set = set()
        visits = 0

        def gather(start: str, wanted: dict | None, depth: int) -> None:
            """Junta o que "start" oferece. O que é achado primeiro vale mais.

            Ordem: o que o arquivo define, o que ele repassa pelo nome e só
            então o que vem pelos "*". wanted: None quer tudo; senão
            {nome aqui: nomes com que sai no topo}.
            """
            nonlocal visits
            asked = (
                None
                if wanted is None
                else frozenset((k, tuple(v)) for k, v in wanted.items())
            )
            queue = deque([(start, depth)])
            queued = {start}
            while queue and visits < MAX_BARREL and len(found) < MAX_NAMES:
                path, depth = queue.popleft()
                if (path, asked) in seen:
                    continue
                seen.add((path, asked))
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
                        if exposed not in found:
                            origins[target][original].append(exposed)
                for target, names in origins.items():
                    gather(target, names, depth + 1)
                    # sem chegar à definição, vale a origem citada no repasse
                    for exposed_names in names.values():
                        for exposed in exposed_names:
                            found.setdefault(exposed, target)

                for target in stars[:MAX_BARREL]:
                    if target not in queued:
                        queued.add(target)
                        queue.append((target, depth + 1))

        gather(root, None, 0)
        return found
