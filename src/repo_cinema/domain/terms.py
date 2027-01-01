"""Palavras comuns da programação, explicadas para quem nunca programou."""

import re
from typing import NamedTuple

from repo_cinema.domain.analysis import Term


class _Common(NamedTuple):
    name: str
    meaning: str
    # quando a palavra solta teria outro sentido ("porta de entrada"), ou tem variações
    pattern: str = ""


_COMMON = (
    _Common("Git", "Programa que guarda o histórico do código e baixa projetos."),
    _Common("GitHub", "Site onde o código fica guardado e a equipe revisa mudanças."),
    _Common(
        "repositório",
        "A pasta do projeto com todo o seu histórico de mudanças.",
        r"reposit[óo]rios?",
    ),
    _Common("branch", "Uma linha separada de trabalho, que não mexe na principal."),
    _Common("commit", "Um conjunto de mudanças gravado no histórico do Git."),
    _Common(
        "pull request",
        "Pedido para juntar a sua mudança ao projeto. A equipe revisa antes. "
        "A sigla é PR.",
        r"pull requests?|(?-i:PRs?)",
    ),
    _Common("terminal", "Janela onde se digitam comandos para o computador."),
    _Common("Docker", "Programa que roda o sistema em caixas prontas, os contêineres."),
    _Common(
        "contêiner",
        "Caixa isolada que traz um programa com tudo de que ele precisa para rodar.",
        r"cont[êe]iner(?:es)?|containers?",
    ),
    _Common("Node.js", "Programa que roda JavaScript fora do navegador."),
    _Common(
        "npm", "Baixa as bibliotecas de um projeto JavaScript e roda seus comandos."
    ),
    _Common("JavaScript", "A linguagem que os navegadores entendem."),
    _Common(
        "TypeScript",
        "JavaScript com tipos: avisa de muitos erros antes de o programa rodar.",
    ),
    _Common("Python", "Linguagem de programação muito usada em servidores e dados."),
    _Common("CSS", "Linguagem que define cores, letras e posições em uma página."),
    _Common("HTML", "Linguagem que descreve o conteúdo de uma página da internet."),
    _Common(
        "biblioteca",
        "Código pronto, feito por outras pessoas, que o projeto usa.",
        # com maiúscula é o nome de uma peça do projeto
        r"(?-i:bibliotecas?)",
    ),
    _Common(
        "dependência",
        "Um código de fora sem o qual o projeto não roda.",
        r"depend[êe]ncias?",
    ),
    _Common(
        "componente",
        "Pedaço de tela que se reaproveita, como um botão ou uma lista.",
        r"componentes? (?:de |do |em )?(?:React|Vue|Angular|Svelte|tela)",
    ),
    _Common("React", "Biblioteca que monta telas em pedaços que se reaproveitam."),
    _Common("frontend", "A parte do sistema que a pessoa vê e usa."),
    _Common("backend", "A parte que roda no servidor, longe dos olhos de quem usa."),
    _Common(
        "servidor",
        "Computador ou programa que recebe pedidos pela rede e responde.",
        r"servidor(?:es)?",
    ),
    _Common(
        "localhost", "O endereço do seu próprio computador. Só você abre essa página."
    ),
    _Common(
        "porta",
        "Número que separa os programas de rede de um mesmo computador.",
        r"porta \d{2,5}",
    ),
    _Common(
        "API", "Conjunto de pedidos que um programa aceita de outros.", r"(?-i:APIs?)"
    ),
    _Common(
        "rota",
        "Endereço que o servidor atende, como /login, e o que ele faz ali.",
        r"rotas?",
    ),
    _Common("HTTP", "As regras com que navegador e servidor trocam pedidos."),
    _Common("HTTPS", "HTTP protegido: quem está no meio do caminho não lê."),
    _Common("TLS", "A proteção que embaralha os dados enquanto viajam pela rede."),
    _Common("GET", "Pedido HTTP que só lê dados."),
    _Common("POST", "Pedido HTTP que envia dados, em geral para criar algo."),
    _Common("PUT", "Pedido HTTP que troca um dado por outro."),
    _Common("PATCH", "Pedido HTTP que muda parte de um dado."),
    _Common(
        "status 200",
        "Resposta do servidor: deu certo.",
        r"(?:status|código|resposta|responde) 200|200 OK",
    ),
    _Common(
        "erro 400",
        "Resposta do servidor: o pedido veio com algo errado.",
        r"(?:erro|status|código) 400",
    ),
    _Common("401", "Resposta do servidor: falta entrar com uma conta válida."),
    _Common("403", "Resposta do servidor: a conta não tem permissão para isso."),
    _Common("404", "Resposta do servidor: isso não existe."),
    _Common(
        "erro 500",
        "Resposta do servidor: ele falhou por dentro.",
        r"(?:erro|status|código) 500",
    ),
    _Common("JSON", "Formato de texto para trocar dados, em pares de nome e valor."),
    _Common("SQL", "Linguagem para ler e mudar dados em um banco."),
    _Common(
        "migração",
        "Arquivo que muda as tabelas do banco sem perder os dados.",
        r"migraç(?:ão|ões)",
    ),
    # "o hash do link" é outra coisa: a parte do endereço depois do #
    _Common(
        "hash",
        "Resumo embaralhado de um dado. Não dá para voltar atrás.",
        r"hash(?:es)? d[ae]s? senhas?",
    ),
    _Common(
        "token",
        "Um crachá digital: quem mostra é aceito sem digitar a senha de novo.",
        r"tokens?",
    ),
    _Common("JWT", "Um tipo de token assinado, que revela se alguém o alterou."),
    _Common("SMTP", "A forma padrão de um programa enviar e-mails."),
    _Common("cache", "Cópia guardada por perto para responder mais rápido."),
    _Common("CDN", "Rede que entrega arquivos de um ponto perto de quem pede."),
    _Common("deploy", "Pôr uma versão do sistema no ar."),
    _Common("CI", "Testes que rodam sozinhos a cada mudança enviada."),
    _Common(
        "cobertura",
        "Parte do código que os testes chegam a rodar.",
        r"cobertura(?! da leitura)",
    ),
    _Common(
        "worker",
        "Programa que faz tarefas em segundo plano, sem prender a tela.",
        r"workers?",
    ),
    _Common(
        "variável de ambiente",
        "Valor de configuração que fica fora do código.",
        r"variáve(?:l|is) de ambiente",
    ),
    _Common(
        ".env",
        "Arquivo com as configurações e senhas desta máquina. Nunca "
        "publique nele uma senha de verdade.",
    ),
    _Common("CORS", "Regra que diz quais sites podem chamar este servidor."),
    _Common("log", "Registro do que o programa fez, para investigar depois.", r"logs?"),
    _Common(
        "volume",
        "Pasta do Docker que guarda os dados quando o contêiner é apagado.",
        r"volumes? do Docker",
    ),
    _Common("pre-commit", "Conferências que rodam sozinhas antes de gravar no Git."),
    _Common("PNG", "Formato de imagem feito de pontos, que aceita fundo transparente."),
    _Common("SVG", "Imagem feita de formas: amplia sem perder qualidade."),
    _Common("MIT", "Licença que deixa usar, mudar e vender o código, sem garantia."),
)
# sem estas, quem nunca programou não passa do primeiro comando
FIRST_STEPS = frozenset(
    {
        "Git",
        "terminal",
        "Docker",
        "Node.js",
        "npm",
        "localhost",
        "pull request",
        "cobertura",
        ".env",
    }
)
_CODE = re.compile(r"```.*?```|`[^`]*`", re.DOTALL)
_ADDRESS = re.compile(r"\]\([^)]*\)|https?://")


def common_in(text: str, known: list[Term]) -> list[Term]:
    """As palavras comuns que o texto usa, menos as que já têm explicação em known.

    Cada uma vem como está escrita no texto: é por esse nome que a página a encontra.
    """
    text = _ADDRESS.sub(" ", text)
    prose = _CODE.sub(" ", text)
    told = [name for term in known for name in _names(term.term)]
    found = []
    for item in _COMMON:
        pattern = item.pattern or re.escape(item.name)
        # sigla só vale em maiúsculas: "get" e "post" são palavras comuns
        flags = 0 if item.name.isupper() else re.IGNORECASE
        whole = re.compile(pattern, flags)
        if any(whole.fullmatch(name) for name in told):
            continue
        cited = re.compile(rf"(?<![\w@/.-])(?:{pattern})(?![\w/-])", flags)
        # a frase antes do comando: em código, a página não põe a dica
        if match := cited.search(prose) or cited.search(text):
            found.append(Term(term=_label(item, match[0]), meaning=item.meaning))
    return found


def cites(text: str, term: str) -> bool:
    name = _names(term)[0]
    return bool(re.search(rf"(?<!\w){re.escape(name)}s?(?!\w)", text, re.IGNORECASE))


def _names(term: str) -> list[str]:
    # "Firestore (banco)": o que vem entre parênteses não se repete no texto
    name = re.sub(r"\s*\(.*?\)", "", term).strip() or term
    return [name, *re.findall(r"\(([^)]+)\)", term), *name.split("/")]


def _label(item: _Common, match: str) -> str:
    # "docker" no comando é o Docker; "rotas" e "porta 8000" ficam como estão
    if match.casefold() == item.name.casefold():
        return item.name
    # começo de frase não é nome próprio
    return match.lower() if match.istitle() else match
