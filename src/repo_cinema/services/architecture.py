"""Fatos do repositório e validação da análise escrita pela LLM."""

from collections import Counter
from pathlib import PurePosixPath

from repo_cinema.domain import diagram, facts, file_rules, redaction, report
from repo_cinema.domain import repository_map as places
from repo_cinema.domain.analysis import Analysis, Claim, Evidence
from repo_cinema.services import dependencies as dependency_graph
from repo_cinema.services import mapping, page
from repo_cinema.services.repository import Project, get_project

MAX_ERRORS = 50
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

    for component in analysis.components:
        for n, path in enumerate(component.paths):
            component.paths[n] = wanted = mapping.normalize_path(path)
            if not any(
                known == wanted or known.startswith(f"{wanted}/")
                for known in inventory.files
            ):
                errors.append(f"components.{component.id}: não existe no mapa: {path}")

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
        "warnings": [*_warnings(coverage), *checked.warnings],
        "report": None,
        "saved_to": None,
    }
    if errors:
        return result

    # o roteiro do vídeo parte desta análise
    project.cache["analysis"] = analysis
    text = report.render(project.name, analysis, coverage)
    # o documento é texto da LLM: pode ter copiado um segredo do código
    text = "\n".join(redaction.redact(text.split("\n")))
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


def _folder(path: str) -> str:
    parts = PurePosixPath(path).parts[:-1]
    return "/".join(parts[:3]) or "."
