# Como medir a leitura do repositório

## Ligações conferidas à mão

`repositories.json` lista repositórios públicos, cada um num commit fixo, e ligações
entre arquivos conferidas no código:

    uv run python scripts/measure_reading.py             # resumo
    uv run python scripts/measure_reading.py C:\temp\golden -v   # mostra o que faltou

Precisa de rede na primeira vez, para baixar os repositórios.

## Contra o compilador

`scripts/compare_with_compiler.py` usa como gabarito o índice SCIP gerado pelo
compilador de cada linguagem: `scip-go`, `scip-typescript`, `rust-analyzer scip`,
`scip-dotnet`, `scip-python` ou `scip_dart`. Para Java, o gabarito veio da análise do
próprio `javac`, sem gerar classes. Gerar o índice compila o projeto, então faça isso só com
repositórios em que você confia e nunca dentro do motor.

| Repositório | Linguagem | Usado para ajustar | Precisão | Abrangência |
|---|---|---|---|---|
| wild-workouts-go-ddd-example | Go | sim | 1,00 | 0,96 |
| gitea (6 mil arquivos) | Go | sim | 0,99 | 0,90 |
| gitleaks | Go | não | 1,00 | 0,98 |
| CleanArchitecture | C# | sim | 0,95 | 0,92 |
| ContosoUniversityDotNetCore-Pages | C# | uma correção | 0,97 | 0,96 |
| create-t3-turbo | TypeScript | sim | 0,93 | 0,88 |
| hono | TypeScript | não | 0,98 | 0,87 |
| ripgrep | Rust | sim | 0,86 | 0,91 |
| axum | Rust | não | 0,84 | 0,69 |
| flutter-wonderous-app | Dart | sim | 0,84 | 0,68 |
| full-stack-fastapi-template | Python | sim | 1,00 | 1,00 |
| httpx | Python | não | 0,82 | 0,96 |
| flask | Python | uma correção | 0,88 | 0,84 |
| celery | Python | não | 0,96 | 0,80 |
| spring-petclinic | Java | não | 1,00 | 0,82 |
| spring-petclinic-microservices | Java | não | 1,00 | 0,96 |
| gson | Java | não | 1,00 | 0,99 |
| commons-lang | Java | não | 1,00 | 0,97 |

Os testes em `tests/` não dependem de nada disso.
