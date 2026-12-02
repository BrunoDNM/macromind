# Auditoria do MacroMind — 05/11/2026

Inspeção realizada antes das mudanças: `app.py`, todos os módulos `src/`, testes,
README, dependências e metadados do SQLite. Não há repositório Git nesta pasta.
Baseline: **35 testes passaram** com Python 3.12.14. O cache declarava BCB SGS 433,
561 meses de jan/1980 a set/2026, coletado em 04/11/2026. Essa declaração local
não é prova independente de autenticidade; a nova coleta guarda o conteúdo bruto.

| Gravidade | Evidência e problema | Correção |
|---|---|---|
| Crítica | `run_backtest` denomina origem o primeiro dia do último mês observado, antes da publicação do IPCA; README promete informação disponível | Motor de pesquisa usa fechamento de mês UTC, snapshots com disponibilidade e modo estrito que falha sem vintages; MVP explicitamente marcado retrospectivo experimental |
| Alta | `save_series` apaga observações; sem vintages, URL, unidade ou hash | Cache legado preservado; repositório de pesquisa imutável com snapshots e metadados, MySQL e Alembic |
| Alta | `ARIMAForecaster.fit` ignora todos os warnings, inclusive não convergência | Avisos registrados; não convergência rejeitada; pesquisa registra falhas e exige painel comum completo |
| Alta | Persistência aceita infinitos e lacunas; leitura descarta linhas inválidas silenciosamente | Validação mensal única na gravação/leitura; falha explícita diante de corrupção |
| Alta | `calculate_metrics` aceita NaN/inf e poderia misturar horizontes | Validação de finitude; motor novo agrupa alvo/horizonte/janela/informação e valida pares |
| Média | Apenas h=1, janela expansiva, sem baseline sazonal ou ML não linear | Rolling-origin, janelas expansiva/60/120, h=1/3/6, sazonal, Ridge, SARIMA e HistGradientBoosting |
| Média | Sem seleção temporal, intervalos, incerteza ou regimes | Seleção interna walk-forward sem teste externo; intervalos condicionais SARIMA; bootstrap em blocos e DM HAC exploratório; regimes definidos na origem |
| Média | Sem API, migrações, configuração ou integrações MySQL | FastAPI/OpenAPI, Alembic, Compose, variáveis de ambiente, testes de integração |
| Média | Dependências em faixas, cache local não distribuível, sem manifest de experimento | Lock de versões, snapshots CSV/JSON, hashes, configuração, versões e previsões exportáveis |
| Média | Importação CSV chamada real sem comprovação | CSV do usuário identificado como procedência não verificada; pesquisa exige `data_kind` explícito |

Preservado: normalização mensal, rejeição de duplicidades, parsing brasileiro,
defasagens com `shift`, scaler ajustado dentro do treino, split cronológico,
fórmulas originais de MAE/RMSE (corretas para entradas finitas), cache com fallback,
dashboard e interfaces originais. Novas funções ficam em módulos próprios.

Limitação que código não resolve: baixar uma série revisada hoje não reconstrói
o que se sabia no passado. Não se inventaram datas de divulgação ou vintages.
Resultados históricos sem essa evidência continuam experimentais, mesmo após
remover o uso computacional de observações futuras.
