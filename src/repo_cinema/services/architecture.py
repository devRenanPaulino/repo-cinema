"""Fatos do repositório e validação da análise escrita pela LLM."""

import re
from collections import Counter
from itertools import combinations
from pathlib import PurePosixPath

from repo_cinema.domain import diagram, facts, file_rules, redaction, report
from repo_cinema.domain import repository_map as places
from repo_cinema.domain.analysis import Analysis, Claim, Evidence, RecipeStep
from repo_cinema.services import dependencies as dependency_graph
from repo_cinema.services import mapping, page
from repo_cinema.services.repository import Project, get_project

MAX_ERRORS = 50
MIN_RECIPES = 5
_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
_MEASURE = re.compile(
    r"((?:\d+(?:[.,]\d+)?\s+(?:e|a|ou)\s+)*\d+(?:[.,]\d+)?)\s*"
    r"(segundo|minuto|hora|dia|ms|KB|MB|GB)s?\b",
    re.IGNORECASE,
)
_WORKFLOW_DIRS = (".github/workflows/",)
_CI_NAMES = frozenset(
    {".gitlab-ci.yml", "azure-pipelines.yml", "jenkinsfile", "dockerfile"}
)


def analyze_architecture(project_id: str) -> dict:
    project = get_project(project_id)
    cached = project.cache.get("facts")
    if cached is not None:
        return cached

    inventory = mapping.inventory_of(project)
    graph = dependency_graph.graph_of(project)
    imported: Counter[str] = Counter()
    folder_links: Counter[tuple[str, str]] = Counter()
    tables: list[dict] = []
    env_names: set[str] = set()
    services: list[dict] = []
    manifests: dict[str, list[str]] = {}
    ci: list[str] = []
    tests: Counter[str] = Counter()
    truncated: set[str] = set()

    for path, source in sorted(inventory.files.items()):
        name = PurePosixPath(path).name.lower()
        if path.startswith(_WORKFLOW_DIRS) or name in _CI_NAMES:
            ci.append(path)
        if source.role == file_rules.Role.TEST:
            tests[_folder(path)] += 1
        # testes não mostram a arquitetura do sistema
        if source.role == file_rules.Role.TEST or source.lines is None:
            continue

        try:
            _, text = mapping.load_text(project_id, path)
        except (OSError, ValueError):
            continue
        text = "\n".join(mapping.split_lines(text))

        env_names |= facts.env_names_in(path, text)
        if facts.is_compose_file(path):
            services += [{**s, "file": path} for s in facts.compose_services(text)]
        dependencies = facts.manifest_dependencies(path, text)
        if dependencies:
            manifests[path] = dependencies[:40]
            if len(dependencies) > 40:
                truncated.add("dependencies_by_manifest")

        tables += [
            {"name": table, "path": path, "line": line}
            for table, line in facts.tables_in(path, text)
        ]
        for target in graph.get(path, ()):
            imported[target] += 1
            if _folder(path) != _folder(target):
                folder_links[_folder(path), _folder(target)] += 1

    for key, size, limit in (
        ("tables", len(tables), 50),
        ("compose_services", len(services), 30),
        ("environment_variables", len(env_names), 100),
        ("dependencies_by_manifest", len(manifests), 10),
        ("folder_dependencies", len(folder_links), 40),
        ("most_imported_files", len(imported), 15),
        ("ci_and_containers", len(ci), 20),
        ("test_files_by_folder", len(tests), 20),
        ("hidden_for_security", len(inventory.hidden), 30),
    ):
        if size > limit:
            truncated.add(key)

    result = {
        # o repositório em uma página, com quem usa quem
        "file_map": _file_map(project).text(),
        "file_map_legend": (
            "Cada linha é um arquivo ou uma pasta. Depois de > vêm os números do que "
            "ele usa, do mais forte ao mais fraco. * marca os lugares de mais peso. "
            "HTTP, filas, eventos e configuração não aparecem aqui."
        ),
        "most_imported_files": [
            {"path": path, "imported_by": count}
            for path, count in imported.most_common(15)
        ],
        "folder_dependencies": [
            {"from": source, "to": target, "imports": count}
            for (source, target), count in folder_links.most_common(40)
        ],
        "tables": tables[:50],
        "compose_services": services[:30],
        "environment_variables": sorted(env_names)[:100],
        "dependencies_by_manifest": dict(list(manifests.items())[:10]),
        "ci_and_containers": ci[:20],
        "test_files_by_folder": dict(tests.most_common(20)),
        "hidden_for_security": list(inventory.hidden[:30]),
        # listas cortadas: não são o total do projeto
        "truncated": sorted(truncated),
        "note": (
            "Fatos aproximados, tirados por padrões de texto. Confirme com "
            "read_file antes de afirmar. Imports são analisados em Python, "
            "JavaScript, TypeScript, Java, Kotlin, C#, Go, PHP, Rust, Ruby, Dart "
            "e Swift."
        ),
    }
    project.cache["facts"] = result
    return result


def evidence_error(project: Project, item: Evidence) -> str | None:
    """Por que este trecho não serve de prova, ou None se serve."""
    path = mapping.normalize_path(item.path)
    source = mapping.inventory_of(project).files.get(path)
    if source is None:
        return f"arquivo não existe no mapa: {item.path}"
    if not item.start_line <= item.end_line <= (source.lines or 0):
        return f"linhas {item.start_line}-{item.end_line} inválidas em {path}"

    read = project.cache.get("read", {}).get(path, set())
    if not set(range(item.start_line, item.end_line + 1)) <= read:
        return f"{path}:{item.start_line}-{item.end_line} não foi lido com read_file"
    return None


def validate_analysis(project_id: str, analysis: Analysis) -> dict:
    project = get_project(project_id)
    inventory = mapping.inventory_of(project)
    errors: list[str] = []
    code_warnings: list[str] = []

    def check(evidence: list[Evidence], where: str) -> None:
        for item in evidence:
            item.path = mapping.normalize_path(item.path)
            error = evidence_error(project, item)
            if error:
                errors.append(f"{where}: {error}")

    def check_claim(claim: Claim, where: str) -> None:
        if claim.kind == "fact" and not claim.evidence:
            errors.append(f"{where}: um fato precisa de evidência")
        check(claim.evidence, where)

    ids = [c.id for c in analysis.components]
    for repeated in [i for i, n in Counter(ids).items() if n > 1]:
        errors.append(f"components: id repetido: {repeated}")

    def check_id(value: str, where: str) -> None:
        if value not in ids:
            errors.append(f"{where}: componente inexistente: {value}")

    for component in analysis.components:
        check(component.evidence, f"components.{component.id}")
    for n, link in enumerate(analysis.connections):
        check_id(link.source, f"connections[{n}]")
        check_id(link.target, f"connections[{n}]")
        check(link.evidence, f"connections[{n}]")
    for n, flow in enumerate(analysis.flows):
        for m, step in enumerate(flow.steps):
            check_id(step.component, f"flows[{n}].steps[{m}]")
            check(step.evidence, f"flows[{n}].steps[{m}]")
        check_claim(flow.on_error, f"flows[{n}].on_error")
    for n, folder in enumerate(analysis.folders):
        prefix = mapping.normalize_path(folder.path)
        prefix = f"{prefix}/" if prefix else ""  # "." é a raiz
        if not any(path.startswith(prefix) for path in inventory.files):
            errors.append(f"folders[{n}]: pasta não existe: {folder.path}")

    groups = {
        "uses": analysis.uses,
        "data": analysis.data,
        "how_to_change": analysis.how_to_change,
        "decisions.reason": [d.reason for d in analysis.decisions],
        "failures.effect": [f.effect for f in analysis.failures],
        **{f"operations.{key}": value for key, value in analysis.operations},
    }
    for where, claims in groups.items():
        for n, claim in enumerate(claims):
            check_claim(claim, f"{where}[{n}]")

    def existing(path: str, where: str) -> str:
        wanted = mapping.normalize_path(path)
        if not any(
            known == wanted or known.startswith(f"{wanted}/")
            for known in inventory.files
        ):
            errors.append(f"{where}: não existe no mapa: {path}")
        return wanted

    for component in analysis.components:
        for n, path in enumerate(component.paths):
            component.paths[n] = existing(path, f"components.{component.id}")
    guide = analysis.start_here
    if guide:
        if guide.explain and len(guide.explain) != len(guide.run):
            errors.append(
                f"start_here.explain tem {len(guide.explain)} itens e run, "
                f"{len(guide.run)}: escreva um por comando"
            )
        if any("```" in command for command in guide.run):
            errors.append("start_here.run: só comandos, sem as cercas ```")
        # item vazio sai junto com a sua explicação
        kept = [n for n, command in enumerate(guide.run) if command.strip()]
        for where, number in (
            ("result_after", guide.result_after),
            *(("cautions", caution.command) for caution in guide.cautions),
        ):
            if number and number - 1 not in kept:
                errors.append(f"start_here.{where}: run não tem o comando {number}")
        if not errors:
            # sem os vazios, a numeração anda
            if guide.result_after:
                guide.result_after = kept.index(guide.result_after - 1) + 1
            for caution in guide.cautions:
                caution.command = kept.index(caution.command - 1) + 1
        guide.explain = [guide.explain[n] for n in kept if n < len(guide.explain)]
        guide.run = _clean_commands([guide.run[n] for n in kept])
        for n, claim in enumerate(guide.pull_request):
            check_claim(claim, f"start_here.pull_request[{n}]")
    for n, file in enumerate(guide.files if guide else []):
        file.path = mapping.normalize_path(file.path)
        if file.path not in inventory.files:
            errors.append(f"start_here.files[{n}]: arquivo não existe: {file.path}")
    for n, recipe in enumerate(analysis.recipes):
        for m, step in enumerate(recipe.steps):
            step.path = existing(step.path, f"recipes[{n}].steps[{m}]")
            if step.line:
                line = Evidence(
                    path=step.path, start_line=step.line, end_line=step.line
                )
                check([line], f"recipes[{n}].steps[{m}].line")
            if step.before or step.after:
                where = f"recipes[{n}].steps[{m}]"
                if any(line.lstrip().startswith("```") for line in _shown(step)):
                    errors.append(f"{where}: só código, sem as cercas ```")
                found, warning = _change(project, step)
                if found:
                    check([found], f"{where}.before")
                if warning:
                    code_warnings.append(f"{where}: {warning}")
    for n, item in enumerate(analysis.defaults):
        item.path = mapping.normalize_path(item.path)
        line = Evidence(path=item.path, start_line=item.line, end_line=item.line)
        check([line], f"defaults[{n}]")
        # o valor vem solto, sem o nome ao lado: quem diz se é segredo é a linha
        if _is_secret_line(project, item.path, item.line):
            item.value = redaction.MASK

    coverage = _coverage(project, analysis)
    checked = diagram.check(
        analysis,
        dependency_graph.graph_of(project),
        inventory.files,
        _file_map(project),
    )

    result = {
        "valid": not errors,
        "errors": errors[:MAX_ERRORS],
        "total_errors": len(errors),
        "warnings": [
            *_warnings(coverage),
            *_guide_warnings(project, analysis),
            *code_warnings,
            *_contradictions(analysis),
            *checked.warnings,
        ],
        "report": None,
        "saved_to": None,
    }
    if errors:
        return result

    # o roteiro do vídeo parte desta análise
    project.cache["analysis"] = analysis
    text = report.render(project.name, analysis, coverage, project.file_url)
    # o documento é texto da LLM: pode ter copiado um segredo do código
    text = "\n".join(redaction.redact(text.split("\n"), prose=True))
    project.cache["report"] = text
    project.cache["diagram"] = diagram.describe(analysis, checked.unseen)
    # os vídeos contavam a análise anterior
    project.cache["videos"] = {}
    try:
        result["saved_to"] = str(page.save(project))
    except OSError:
        # sem arquivo, o texto é o único jeito de o usuário receber o relatório.
        # Gravado, ele não volta: seriam milhares de tokens repetidos a cada envio
        result["report"] = text
        result["warnings"].append("Não consegui gravar o player.html no disco")

    return result


def _is_secret_line(project: Project, path: str, line: int) -> bool:
    try:
        _, text = mapping.load_text(project.project_id, path)
    except (OSError, ValueError):
        return False
    source = mapping.split_lines(text)
    masked = redaction.redact(source, path)
    return line <= len(source) and source[line - 1] != masked[line - 1]


def _shown(step: RecipeStep) -> list[str]:
    return [*step.before, *step.after]


def _change(project: Project, step: RecipeStep) -> tuple[Evidence | None, str]:
    """Troca before e after pelo que pode ser mostrado: o texto do arquivo, mascarado.

    Devolve onde before está, para conferir se foi lido, e o que há de errado.
    """
    before = [line.rstrip() for line in step.before]
    shown, place = [], None
    try:
        _, text = mapping.load_text(project.project_id, step.path)
        source = mapping.split_lines(text)
    except (OSError, ValueError):
        source = []  # pasta, arquivo novo ou grande demais
    # o arquivo inteiro antes de recortar: o meio de uma chave não é reconhecível
    masked = redaction.redact(source, step.path)
    size = len(before)
    places = [
        n
        for n in range(len(source) - size + 1 if size else 0)
        if all(
            wanted in (real.rstrip(), hidden.rstrip())
            for wanted, real, hidden in zip(
                before, source[n : n + size], masked[n : n + size], strict=True
            )
        )
    ]
    if places:
        # texto repetido no arquivo: vale o mais perto da linha dada
        first = min(places, key=lambda n: abs(n + 1 - (step.line or 1)))
        shown = masked[first : first + size]
        place = Evidence(
            path=step.path,
            start_line=first + 1,
            end_line=min(first + size, len(source)),
        )
        step.line = step.line or first + 1
    # uma linha escondida no arquivo não volta por after
    hidden_lines = {
        real.strip(): hidden
        for real, hidden in zip(source, masked, strict=True)
        if real != hidden
    }
    after = redaction.redact([line.rstrip() for line in step.after], step.path)
    step.after = [hidden_lines.get(line.strip(), line) for line in after]
    # só aparece como código atual o que está no arquivo
    step.before = shown

    if before and not place:
        return None, (
            f"before não está em {step.path} e não será mostrado. Copie as linhas "
            "inteiras, com os espaços do começo"
        )
    if not step.after:
        return place, "falta after: mostre como o trecho fica"
    if step.after == step.before:
        return place, "after repete o que o arquivo já tem"
    return place, ""


def _file_map(project: Project) -> places.RepositoryMap:
    cached = project.cache.get("file_map")
    if cached is None:
        code = {
            path: source
            for path, source in mapping.inventory_of(project).files.items()
            if source.language in file_rules.CODE_LANGUAGES
            and source.role != file_rules.Role.TEST
            and source.lines
        }
        cached = places.build(
            {path: source.lines for path, source in code.items()},
            dependency_graph.graph_of(project),
            frozenset(
                path
                for path, source in code.items()
                if source.role == file_rules.Role.ENTRY_POINT
            ),
        )
        project.cache["file_map"] = cached
    return cached


def _coverage(project: Project, analysis: Analysis) -> report.Coverage:
    inventory = mapping.inventory_of(project)
    read = project.cache.get("read", {})

    important = sorted(
        (f.role, f.path, f.lines)
        for f in inventory.files.values()
        if f.role in file_rules.IMPORTANT_ROLES and f.lines
    )
    described = {mapping.normalize_path(f.path).split("/")[0] for f in analysis.folders}
    missing = {
        path.split("/")[0]
        for path, f in inventory.files.items()
        if "/" in path
        and not path.startswith(".")
        and f.language in file_rules.CODE_LANGUAGES
    } - described

    return report.Coverage(
        total=len(inventory.files),
        opened=sum(path in inventory.files for path in read),
        unread=tuple(path for _, path, _ in important if path not in read),
        partial=tuple(
            path
            for _, path, lines in important
            if path in read and len(read[path]) < lines
        ),
        undescribed_folders=tuple(sorted(missing)),
    )


def _warnings(coverage: report.Coverage) -> list[str]:
    warnings: list[str] = []

    for message, items in (
        ("arquivos importantes não lidos", coverage.unread),
        ("arquivos importantes lidos só em parte", coverage.partial),
    ):
        if items:
            warnings.append(f"{len(items)} {message}: {', '.join(items[:15])}")

    if coverage.undescribed_folders:
        folders = ", ".join(coverage.undescribed_folders)
        warnings.append(f"Pastas com código sem descrição: {folders}")

    return warnings


def _guide_warnings(project: Project, analysis: Analysis) -> list[str]:
    """O que falta para o relatório ajudar já no primeiro minuto."""
    warnings = []
    guide = analysis.start_here
    missing = [
        name
        for name, filled in (
            ("glossary", analysis.glossary),
            ("start_here", guide and guide.run and guide.files),
            ("recipes", analysis.recipes),
            ("start_here.needs", not guide or guide.needs),
            ("start_here.explain", not guide or guide.explain),
            ("start_here.result", not guide or guide.result),
            ("decisions.alternative", any(d.alternative for d in analysis.decisions)),
        )
        if not filled
    ]
    if missing:
        warnings.append(
            f"Vazios ou incompletos: {', '.join(missing)}. É por eles que quem chega "
            "começa. Preencha com o que o repositório mostrar"
        )

    read = project.cache.get("read", {})
    files = mapping.inventory_of(project).files
    cited = [file.path for file in guide.files] if guide else []
    cited += [step.path for recipe in analysis.recipes for step in recipe.steps]
    unread = [p for p in dict.fromkeys(cited) if p in files and p not in read]
    if unread:
        warnings.append(
            "start_here ou recipes citam arquivos que você não abriu: "
            f"{', '.join(unread[:15])}. Leia para confirmar a mudança"
        )
    if len(analysis.recipes) < MIN_RECIPES:
        warnings.append(
            f"{len(analysis.recipes)} recipes: o bom são de {MIN_RECIPES} a 8. Veja se "
            "o código permite trocar um valor, um texto, um atalho ou opção, um "
            "limite, um formato, criar um campo ou uma rota. Se não, siga"
        )
    elif not any(
        recipe.level == "medium" and all(step.after for step in recipe.steps)
        for recipe in analysis.recipes
    ):
        warnings.append(
            "Nenhuma recipe medium tem before e after em todos os passos. Complete uma"
        )
    unlined = [
        f"recipes[{n}].steps[{m}]"
        for n, recipe in enumerate(analysis.recipes)
        for m, step in enumerate(recipe.steps)
        if step.path in files and not step.line
    ]
    if unlined:
        warnings.append(
            f"Passos sem line: {', '.join(unlined[:15])}. Com ela, o link abre no "
            "lugar da mudança"
        )
    return warnings


def _contradictions(analysis: Analysis) -> list[str]:
    """Trechos que citam a mesma prova com medidas diferentes, como 10 s e 30 s."""
    told = [
        (f"flows[{n}].steps[{m}]", step.action, step.evidence)
        for n, flow in enumerate(analysis.flows)
        for m, step in enumerate(flow.steps)
    ]
    groups = {
        "uses": analysis.uses,
        "data": analysis.data,
        "how_to_change": analysis.how_to_change,
        "decisions.reason": [d.reason for d in analysis.decisions],
        "failures.effect": [f.effect for f in analysis.failures],
        "flows.on_error": [f.on_error for f in analysis.flows],
        **{f"operations.{key}": value for key, value in analysis.operations},
    }
    told += [
        (f"{where}[{n}]", claim.text, claim.evidence)
        for where, claims in groups.items()
        for n, claim in enumerate(claims)
    ]
    measured = [
        (where, measures, {(e.path, e.start_line) for e in evidence})
        for where, text, evidence in told
        if (measures := _measures(text))
    ]
    found = [
        f"{a} e {b} ({unit})"
        for (a, ours, proof), (b, theirs, other) in combinations(measured, 2)
        if proof & other
        for unit in ours.keys() & theirs.keys()
        if not (ours[unit] <= theirs[unit] or theirs[unit] <= ours[unit])
    ]
    if not found:
        return []
    return [
        (
            f"Mesma prova, números diferentes: {'; '.join(found[:10])}. Releia o "
            "código: corrija, ou diga em cada trecho quando vale cada número"
        )
    ]


def _measures(text: str) -> dict[str, set[str]]:
    found: dict[str, set[str]] = {}
    for numbers, unit in _MEASURE.findall(text):
        # "0,5 e 10 segundos" são dois números com a mesma unidade
        found.setdefault(unit.lower(), set()).update(
            number.replace(",", ".") for number in _NUMBER.findall(numbers)
        )
    return found


def _clean_commands(commands: list[str]) -> list[str]:
    split = [[line for line in c.splitlines() if line.strip()] for c in commands]
    # todas juntas: um segredo pode ocupar mais de um item
    clean = iter(redaction.redact([line for c in split for line in c], "comandos.sh"))
    return ["\n".join(next(clean) for _ in lines) for lines in split]


def _folder(path: str) -> str:
    parts = PurePosixPath(path).parts[:-1]
    return "/".join(parts[:3]) or "."
