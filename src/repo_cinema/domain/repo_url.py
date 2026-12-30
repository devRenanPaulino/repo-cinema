import os
import re
from dataclasses import dataclass
from urllib.parse import urlparse

_SEGMENT_PATTERN = re.compile(r"^[A-Za-z0-9._][A-Za-z0-9._-]*$")

DEFAULT_ALLOWED_HOSTS = frozenset(
    [
        "github.com",
        "dev.azure.com",
        "gitlab.com",
        "bitbucket.org",
    ]
)


def _get_allowed_hosts() -> frozenset[str]:
    extra = os.getenv("ALLOWED_GIT_HOSTS", "")
    if not extra.strip():
        return DEFAULT_ALLOWED_HOSTS
    custom = {h.strip().lower() for h in extra.split(",") if h.strip()}
    return DEFAULT_ALLOWED_HOSTS | custom


def _validate_segment(field_name: str, value: str) -> None:
    if value in ("", ".", "..") or not _SEGMENT_PATTERN.fullmatch(value):
        raise ValueError(f"{field_name} inválido: {value!r}")


@dataclass(frozen=True)
class RepoUrl:
    host: str
    owner: str
    name: str
    project: str | None = None

    def __post_init__(self) -> None:
        if self.host not in _get_allowed_hosts():
            raise ValueError(f"Host não permitido: {self.host}")

        _validate_segment("owner", self.owner)
        _validate_segment("name", self.name)

        if self.project is not None:
            _validate_segment("project", self.project)

    @classmethod
    def parse(cls, url: str) -> "RepoUrl":
        parsed = urlparse(url.strip())

        if parsed.scheme != "https":
            raise ValueError("A URL deve usar o protocolo https")

        if parsed.username or parsed.password:
            raise ValueError("A URL não deve conter usuário ou senha")

        if parsed.query or parsed.fragment:
            raise ValueError("A URL não deve conter parâmetros ou fragmentos")

        host = (parsed.hostname or "").lower()
        parts = [part for part in parsed.path.split("/") if part]

        # Azure DevOps
        if host == "dev.azure.com":
            if len(parts) != 4 or parts[2] != "_git":
                raise ValueError(
                    "URL do Azure DevOps deve seguir o padrão org/projeto/_git/repo"
                )
            owner, project, _, name = parts

        # GitHub, GitLab e Bitbucket
        else:
            if len(parts) != 2:
                raise ValueError(
                    "A URL deve conter exatamente owner e nome do repositório"
                )
            owner, name = parts
            project = None

        name = name.removesuffix(".git")

        return cls(host=host, owner=owner, name=name, project=project)

    @property
    def clone_url(self) -> str:
        if self.host == "dev.azure.com" and self.project:
            return f"https://{self.host}/{self.owner}/{self.project}/_git/{self.name}"
        return f"https://{self.host}/{self.owner}/{self.name}.git"

    def file_url(self, commit: str) -> str | None:
        """Modelo do endereço de um arquivo, com {path} e {line}.

        None quando não se sabe como o host monta esse endereço.
        """
        base = f"https://{self.host}/{self.owner}/{self.name}"
        if self.host == "github.com":
            return f"{base}/blob/{commit}/{{path}}#L{{line}}"
        if self.host == "gitlab.com":
            return f"{base}/-/blob/{commit}/{{path}}#L{{line}}"
        if self.host == "bitbucket.org":
            return f"{base}/src/{commit}/{{path}}#lines-{{line}}"
        if self.host == "dev.azure.com":
            # o Azure não aceita "HEAD" como versão: sem commit, abre a branch padrão
            version = "" if commit == "HEAD" else f"&version=GC{commit}"
            return (
                f"https://{self.host}/{self.owner}/{self.project}/_git/{self.name}"
                "?path=/{path}&line={line}&lineEnd={line}&lineStartColumn=1"
                f"&lineEndColumn=1{version}"
            )
        return None
