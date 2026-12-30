"""Imagens que o README mostra: quais servem para o vídeo e o que dizem os bytes delas.

Os filtros seguem os do GitDiagram (licença MIT). Muitos README não têm imagem, ou só
têm selos: o vídeo precisa funcionar sem nenhuma.
"""

import posixpath
import re
import struct
from dataclasses import dataclass
from urllib.parse import unquote, urlsplit

MAX_CANDIDATES = 12
# as imagens que importam ficam no começo
SCAN_CHARS = 100_000
MIN_WIDTH, MIN_HEIGHT, MAX_SIDE = 320, 180, 5_000
# mais larga que isso é uma faixa ou um logotipo
MAX_RATIO = 4

# todo quantificador tem limite: nenhum README deixa a busca lenta
_IMAGE = re.compile(
    r"!\[([^\[\]]{0,300})\]\(\s{0,20}<?([^()\s<>]{1,1000})>?"
    r"(?:\s{1,20}\"[^\"]{0,300}\")?\s{0,20}\)"
    r"|<img\b([^<>]{0,2000})>",
    re.IGNORECASE,
)
_SRC = re.compile(r"\bsrc\s{0,5}=\s{0,5}[\"']([^\"']{1,1000})[\"']", re.IGNORECASE)
_ALT = re.compile(r"\balt\s{0,5}=\s{0,5}[\"']([^\"']{0,300})[\"']", re.IGNORECASE)
_NOISE = re.compile(
    r"(?:^|[^a-z])(?:badges?|logos?|icons?|banner|sponsors?|avatars?|button|favicon|"
    r"contributors?|stars?|discord|twitter|coffee)(?:[^a-z]|$)",
    re.IGNORECASE,
)
_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp")
# endereços que levam ao próprio repositório: /dono/nome/(blob|raw)/ramo/caminho
_OWN_HOSTS = {"github.com": 5, "raw.githubusercontent.com": 4}


@dataclass(frozen=True)
class Candidate:
    path: str
    alt: str


def candidates(readme: str, folder: str, slug: str) -> list[Candidate]:
    """slug: "dono/nome", para reconhecer endereços do próprio repositório."""
    found: dict[str, Candidate] = {}
    for alt, target, tag in _IMAGE.findall(readme[:SCAN_CHARS]):
        if tag:
            source = _SRC.search(tag)
            described = _ALT.search(tag)
            target = source[1] if source else ""
            alt = described[1] if described else ""
        path = _local(target, folder, slug)
        if path and not _NOISE.search(path) and not _NOISE.search(alt):
            found.setdefault(path, Candidate(path, " ".join(alt.split())[:120]))
        if len(found) == MAX_CANDIDATES:
            break
    return list(found.values())


def _local(target: str, folder: str, slug: str) -> str | None:
    """Caminho dentro do repositório. Nada é baixado de outro endereço."""
    try:
        parts = urlsplit(target)
    except ValueError:
        return None
    path = unquote(parts.path)
    # no Windows, "\\servidor\pasta" abriria uma conexão com outra máquina
    if "\\" in path:
        return None
    if parts.scheme or parts.netloc:
        cut = _OWN_HOSTS.get(parts.netloc.lower())
        pieces = path.split("/")
        if cut is None or "/".join(pieces[1:3]).lower() != slug.lower():
            return None
        rest = "/".join(pieces[cut - 1 :]).removeprefix("refs/heads/")
        path = "/" + rest.partition("/")[2]
    joined = path if path.startswith("/") else posixpath.join("/", folder, path)
    cleaned = posixpath.normpath(joined).lstrip("/")
    return cleaned if cleaned.lower().endswith(_SUFFIXES) else None


def probe(data: bytes) -> tuple[str, int, int] | None:
    """(tipo, largura, altura) lidos dos bytes, nunca do nome do arquivo."""
    try:
        if data[:8] == b"\x89PNG\r\n\x1a\n":
            width, height = struct.unpack(">II", data[16:24])
            return "image/png", width, height
        if data[:2] == b"\xff\xd8":
            return _probe_jpeg(data)
        if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            return _probe_webp(data)
    except (struct.error, IndexError):
        return None
    return None


def is_useful(width: int, height: int) -> bool:
    if width < MIN_WIDTH or height < MIN_HEIGHT or max(width, height) > MAX_SIDE:
        return False
    return 1 / MAX_RATIO <= width / height <= MAX_RATIO


def _probe_jpeg(data: bytes) -> tuple[str, int, int] | None:
    at = 2
    while at + 9 < len(data) and data[at] == 0xFF:
        marker = data[at + 1]
        if marker == 0xFF:
            at += 1
            continue
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            height, width = struct.unpack(">HH", data[at + 5 : at + 9])
            return "image/jpeg", width, height
        at += 2 + struct.unpack(">H", data[at + 2 : at + 4])[0]
    return None


def _probe_webp(data: bytes) -> tuple[str, int, int] | None:
    chunk = data[12:16]
    if chunk == b"VP8 ":
        width, height = struct.unpack("<HH", data[26:30])
        return "image/webp", width & 0x3FFF, height & 0x3FFF
    if chunk == b"VP8L":
        [bits] = struct.unpack("<I", data[21:25])
        return "image/webp", (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    if chunk == b"VP8X":
        width = int.from_bytes(data[24:27], "little") + 1
        height = int.from_bytes(data[27:30], "little") + 1
        return "image/webp", width, height
    return None
