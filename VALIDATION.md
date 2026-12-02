# Verificações concluídas — 06/11/2026

## Resultado verificado

Experimento `efe4254d61ffe1f0d511d94e59561cde717f71b42ff7f71f30aa17f0df708350`.
Dados reais oficiais; avaliação retrospectiva **experimental_latest_vintage**.
96 origens, janelas expansiva/60/120 e horizontes 1/3/6; cinco modelos:
**4.320 previsões**, **45 linhas de métricas**, **54 comparações pareadas**.

- Hashes dos CSVs, gráficos e relatório do experimento conferidos.
- Código atual corresponde ao `code_sha256` registrado no experimento.
- MAE/RMSE recalculados independentemente dos resultados armazenados: diferença máxima **0,0**.
- Duas últimas origens reajustadas, incluindo seleção interna, nas três janelas/horizontes e cinco modelos: **90 previsões**, diferença máxima **0,0**.
- Evidência legível por máquina em `reports/<id>/verification.json`.
- Conteúdo bruto e CSV dos seis snapshots oficiais verificados por SHA-256.
- Nova coleta do IPCA coincide exatamente com os meses correspondentes do cache original: diferença máxima **0,0**.
- Inspeção visual dos três gráficos PNG e do painel Streamlit com o experimento calculado.

## Engenharia

- Baseline anterior às alterações: **35 testes passaram**.
- Suíte completa final: **56 testes passaram**, incluindo os casos SQLite e MySQL, sem casos pulados nessa execução.
- Execução registrada: Python **3.12.14**, MySQL local **26.10.0**, SQLAlchemy **2.1.8**; versões completas no manifest e `requirements.lock`.
- MySQL executado em instância isolada, sem porta de rede, com bases distintas para testes e pesquisa. Nenhuma base existente foi modificada.
- Migrações `0001`/`0002` aplicadas e testadas; `alembic check`: **No new upgrade operations detected**.
- Verificados round-trip numérico em DOUBLE e microssegundos de disponibilidade em DATETIME(6).
- API HTTP: health, OpenAPI, catálogo e snapshots responderam 200. Endpoints do experimento retornaram 4.320 previsões e 45 linhas de métricas; métricas idênticas aos CSVs.
- Requisição histórica estrita com snapshot atual bloqueada com HTTP 422.
- Casos automatizados incluem divulgação atrasada, revisão posterior, perturbação de dados futuros, alinhamento, amostras pareadas, parâmetros internos, convergência e corrupção de snapshots.
- Ruff check e format check passaram nos 32 arquivos Python; compileall passou.
- `uv pip check`: 69 pacotes compatíveis.
- Quatro avisos na suíte: depreciação upstream Starlette/httpx e três depreciações NumPy/pandas na fixture sintética de datas. Sem falhas; não foram ocultados.

Comandos utilizados:

```bash
TEST_MYSQL_URL='<base MySQL isolada>' OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 LOKY_MAX_CPU_COUNT=1 python -m pytest
ruff check src tests app.py migrations
ruff format --check src tests app.py migrations
python -m compileall -q src app.py migrations
alembic check
python -m src.cli verify reports/efe4254d61ffe1f0d511d94e59561cde717f71b42ff7f71f30aa17f0df708350
```

## Limitações e itens não verificados

- **Não foi validado desempenho histórico em tempo real.** Faltam vintages e datas confiáveis de disponibilidade para os treinos internos e externos. O modo estrito bloqueia o uso retroativo da coleta atual.
- A repetição integral de todo o experimento não foi feita após a conclusão; foram repetidas 90 previsões e recalculadas todas as métricas.
- Compose/MySQL **8.4.7** e workflow GitHub Actions foram configurados, mas não executados: Docker não está disponível e a pasta não contém metadados Git. O teste real utilizou MySQL 26.10.0.
- Instalação integral em ambiente limpo e reprodução em outros sistemas/BLAS não foram verificadas; ambiente atual, dependências e versões foram conferidos.
- A base numérica do índice IBC-Br não pôde ser confirmada na página de metadados; a unidade índice e a série oficial foram identificadas. Esse indicador não entrou no modelo.
- Indicadores externos foram coletados/versionados, mas não se estimou sua contribuição preditiva. O helper SARIMAX com exógenas não foi validado como experimento multivariado.
- Não foram demonstradas cobertura nominal dos intervalos, estabilidade entre regimes ou superioridade universal de ML. Os ICs e testes são exploratórios.
- A API é local e síncrona; autenticação, carga multiusuário e implantação pública não foram testadas.

O log da primeira tentativa E1, interrompida corretamente por não convergência,
foi preservado em `reports/E1-attempt1.log`; o log completo concluído está em
`reports/E1-run.log`. Nenhuma origem foi removida para obter a conclusão.
