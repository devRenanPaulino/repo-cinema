"""Apelidos de import do JavaScript: tsconfig e pacotes de um monorepo."""

import json
import re
from dataclasses import dataclass
from pathlib import PurePosixPath

CONFIG_NAMES = ("tsconfig.json", "jsconfig.json")

# textos ficam como estão; fora deles, saem comentários e vírgulas sobrando. Texto ou
# comentário sem fim vai até o fim de uma vez: tentar de novo a cada posição travaria
_JSON_NOISE = re.compile(
    r'("(?:[^"\\\n]|\\.)*"?)|//[^\n]*|/\*(?s:.*?)(?:\*/|\Z)|,(?=\s*[}\]])'
)
# um tsconfig de verdade tem poucos apelidos
MAX_ALIASES = 200


@dataclass(frozen=True)
class Alias:
    # pasta do tsconfig: o apelido só vale para arquivos dentro dela
    scope: str
    prefix: str
    suffix: str
    targets: tuple[str, ...]
    # padrão sem "*": só vale para o nome escrito
    exact: bool = False


def load(text: str) -> dict:
    """JSON com comentários, como o tsconfig permite. Vazio se não der para ler."""
    try:
        data = json.loads(_JSON_NOISE.sub(lambda m: m[1] or "", text))
    except (ValueError, RecursionError):
        return {}
    return data if isinstance(data, dict) else {}


def join(folder: str, relative: str) -> str | None:
    """Caminho dentro do repositório, ou None se sair dele."""
    parts = [p for p in folder.split("/") if p]
    for part in relative.split("/"):
        if part == "..":
            if not parts:
                return None
            parts.pop()
        elif part not in (".", ""):
            parts.append(part)
    return "/".join(parts)


def aliases_of(path: str, configs: dict[str, dict]) -> list[Alias]:
    """Apelidos de um tsconfig, herdando do "extends" relativo."""
    scope = _folder(path)
    paths: dict | None = None
    paths_folder = scope
    base_url: str | None = None

    # o arquivo vem antes do que ele estende; numa lista, o último item vale mais.
    # "paths" e "baseUrl" se herdam separados, cada um relativo a quem o declarou
    pending, seen = [path], set()
    while pending and len(seen) < 50:
        current = pending.pop()
        if current in seen or current not in configs:
            continue
        seen.add(current)
        data = configs[current]
        options = data.get("compilerOptions")
        options = options if isinstance(options, dict) else {}
        if paths is None and isinstance(options.get("paths"), dict):
            paths, paths_folder = options["paths"], _folder(current)
        if base_url is None and isinstance(options.get("baseUrl"), str):
            base_url = join(_folder(current), options["baseUrl"])

        parents = data.get("extends")
        for parent in parents if isinstance(parents, list) else [parents]:
            # pacote do npm fica de fora
            if isinstance(parent, str) and parent.startswith("."):
                parent = parent if parent.endswith(".json") else f"{parent}.json"
                pending.append(join(_folder(current), parent) or "")

    base = paths_folder if base_url is None else base_url
    aliases = []
    for pattern, values in list((paths or {}).items())[:MAX_ALIASES]:
        if not isinstance(values, list):
            continue
        prefix, star, suffix = pattern.partition("*")
        targets = tuple(
            found
            for value in values
            if isinstance(value, str) and (found := join(base, value)) is not None
        )
        aliases.append(Alias(scope, prefix, suffix, targets, exact=not star))

    # só com "baseUrl", todo caminho sem "./" pode partir dele
    if base_url is not None:
        everything = f"{base_url}/*" if base_url else "*"
        aliases.append(Alias(scope, "", "", (everything,)))
    return aliases


def wildcard(text: str, prefix: str, suffix: str, exact: bool) -> str | None:
    """O trecho que o "*" do padrão cobre, ou None se o texto não casar."""
    if exact:
        return "" if text == prefix else None
    if len(text) < len(prefix) + len(suffix):
        return None
    if not (text.startswith(prefix) and text.endswith(suffix)):
        return None
    return text[len(prefix) : len(text) - len(suffix)]


def package_entries(folder: str, manifest: dict) -> tuple[str, dict[str, str]] | None:
    """Nome do pacote e o arquivo de cada entrada ("" é o pacote em si)."""
    name = manifest.get("name")
    if not isinstance(name, str) or not name:
        return None

    entries: dict[str, str] = {}
    exports = manifest.get("exports")
    if isinstance(exports, str):
        exports = {".": exports}
    if isinstance(exports, dict):
        for key, value in exports.items():
            while isinstance(value, dict):
                value = next(
                    (
                        value[k]
                        for k in ("types", "import", "default", "require")
                        if k in value
                    ),
                    None,
                )
            if isinstance(value, str) and key.startswith("."):
                found = join(folder, value)
                if found is not None:
                    entries[key.removeprefix(".").strip("/")] = found

    for key in ("source", "types", "module", "main"):
        value = manifest.get(key)
        if isinstance(value, str) and "" not in entries:
            found = join(folder, value)
            if found is not None:
                entries[""] = found

    return name, entries


def _folder(path: str) -> str:
    parent = PurePosixPath(path).parent.as_posix()
    return "" if parent == "." else parent
