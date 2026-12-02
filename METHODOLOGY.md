# Metodologia de pesquisa

## Hipótese e estimando

Hipótese central: modelos de ML superam baselines econométricos na previsão da
inflação brasileira fora da amostra? A resposta é condicional ao alvo, conjunto de
informação, janela, período, função de perda e protocolo de seleção. Não se testa
efeito causal de política monetária nem de indicadores externos.

**Único alvo implementado:** variação mensal do IPCA, em percentual, SGS 433.
Se a origem é o fechamento de março e h=3, o alvo é o IPCA mensal de junho.
Não é a soma/inflação composta entre abril e junho nem a inflação em 12 meses.
MAE/RMSE são expressos em pontos percentuais da variação mensal. A inflação
composta em 12 meses aparece exclusivamente como descritor de regime na origem.

## Tempo, publicação e vintages

- Referência mensal: primeiro dia do mês, sem fuso, apenas uma chave de período.
- Origem: último dia do mês às 23:59:59 UTC, separada do mês de referência.
- `release_at`: divulgação **da versão específica**, quando documentada.
- `available_at`: primeiro instante comprovado em que aquela versão está utilizável.
- `retrieved_at`: conclusão da coleta; nunca equivale automaticamente à divulgação.
- No MySQL os instantes são armazenados em UTC em `DATETIME(6)`, valores em `DOUBLE`.

`strict` reconstrói cada série com `available_at <= origin`, escolhendo a última
versão elegível de cada referência, tanto no treino externo quanto nos folds
internos. Lacunas, duplicidades ambíguas e histórico insuficiente interrompem o
experimento. Não há preenchimento com dados revisados disponíveis posteriormente.
Uma coleta atual usa disponibilidade na coleta, `release_at=null` e
`availability_basis=retrieval`. Portanto **não permite um backtest estrito do
passado**. Marcar um valor revisado como se fosse a primeira publicação é inválido.

Um ledger histórico importado requer `documented_vintage`, divulgação e URL de
evidência que autentique **valor e versão**, não apenas o calendário. O software
valida consistência temporal, mas não autentica a veracidade de uma declaração
fornecida pelo usuário. Nenhum ledger histórico real foi inventado nesta entrega.

`experimental_latest_vintage` exige escolha explícita. Usa os valores atuais e
supõe uma defasagem de divulgação de um mês: no fechamento de t, usa IPCA até t−1.
Isso evita usar o IPCA de t antes da sua divulgação típica, porém não resolve
revisões, republicações ou atrasos excepcionais. Esse modo é **experimental**,
sem alegação de informação histórica perfeita. O IPCA do mês seguinte (h=1) fica
a dois passos da última observação; o motor registra `lead_from_last_observation`.

O calendário do [IBGE](https://www.ibge.gov.br/estatisticas/economicas/precos-e-custos/9256-ipca.html)
distingue referência e divulgação. O [BCB Focus](https://dadosabertos.bcb.gov.br/dataset/expectativas-mercado)
informa cálculo diário e publicação semanal; a data da pesquisa não é tratada
como prova da data de acesso público.

## Rolling-origin e seleção

Cada origem gera previsões para h ∈ {1,3,6}. Janelas externas: expansiva, últimos
60 meses e últimos 120 meses. Todas as combinações usam as mesmas **origens** e
modelos; cada horizonte terá diferentes datas-alvo, mantendo o mesmo número de
origens. A última origem é o último mês observado menos o maior horizonte.
Não se juntam horizontes, janelas, alvos ou modos de informação numa única métrica.

Para cada origem, janela, horizonte e modelo ajustável:

1. Determine a história elegível e o último mês disponível.
2. Escolha duas origens internas `origem − h − 3` e `origem − h − 6` meses.
3. Reconstrua a informação elegível em cada origem interna. Restrinja o início ao
   início do treino externo: nem mesmo a janela interna busca dados anteriores à
   janela externa. Exija ao menos 36 meses por treino interno.
4. Preveja o mês `origem_interna + h`, sem usar observações intermediárias futuras.
5. Use como label de validação a versão conhecida **no treino externo**; nunca
   um label ainda não disponível nele. Selecione menor MAE médio nos dois folds.
6. Reajuste no treino externo completo e preveja o alvo externo intocado.

Os dois folds economizam custo, mas dão seleção ruidosa; a grade é pequena e fixa.
Nenhuma seleção usa o erro externo daquela origem. Em origens seguintes, meses
anteriores do teste podem entrar no treino quando disponíveis, como em operação
rolling-origin. Não se usa split aleatório, tuning global, scaler global ou
early stopping com amostra aleatória. Empates usam a ordem fixa da grade.

## Modelos e informação equivalente

Todos os modelos do experimento principal usam somente IPCA e calendário conhecido:

| Modelo | Especificação / grade fixa |
|---|---|
| Ingênuo | último valor observado em todos os passos |
| Ingênuo sazonal | repete o último ciclo observado de 12 meses |
| Ridge | 12 defasagens + seno/cosseno do mês-alvo; scaler dentro de cada treino; alpha ∈ {0,1; 10; 100} |
| HistGradientBoosting | mesmas features; (folhas,L2) ∈ {(3,1),(7,10)}; 60 iterações, min_samples_leaf=8, early_stopping=False, seed=42 |
| SARIMA | ordem ∈ {(1,0,0),(0,0,1)}, sazonal (1,0,0,12), constante; estacionariedade/invertibilidade impostas |

Ridge/HGB geram a trajetória recursivamente, reutilizando **previsões** em cada
passo intermediário; SARIMA usa previsão multietapas. Não há teacher forcing com
observações futuras. A ordem SARIMA é selecionada pelo mesmo MAE temporal interno.
Avisos numéricos são registrados; ajuste sem convergência é rejeitado. Não se
aceita a primeira tentativa malsucedida: cada SARIMA tenta L-BFGS até 500
iterações e, se necessário, Powell até 500 na mesma especificação. O critério é
convergência numérica, sem consultar o alvo externo; tentativas ficam registradas
inclusive nos folds internos. Se ambas falharem, o ajuste é rejeitado. Não se
troca silenciosamente um modelo malsucedido por um baseline. Se não houver painel
completo, o experimento falha; falhas não desaparecem da amostra de comparação.

Há um helper SARIMAX para covariáveis explicitamente fornecidas no treino e no
horizonte, mas ele não integra a grade principal nem sustenta conclusões desta
entrega. Covariáveis futuras realizadas não são uma opção válida; seria preciso
registrar cenários ou trajetórias previstas apenas com informação da origem e
aplicar a mesma informação aos comparadores. A camada modular externa permite
começar a preservar vintages; ela não torna uma série revisada retroativamente disponível.

## Métricas e intervalos

Para erros `e_i = previsão_i − observado_i`:

`MAE = mean(abs(e_i))`; `RMSE = sqrt(mean(e_i²))`.

Antes de agregar: valores finitos, chave única (origem, alvo, horizonte, janela,
modelo, modo), observação idêntica para os modelos e mesmo intervalo de treino.
O observado é a versão fixa do snapshot de avaliação, identificada por hash,
separada das versões elegíveis para treino. Não se interpreta o primeiro dia do
mês como data em que a inflação se tornou pública.

SARIMA publica intervalos preditivos de 90% com `get_forecast`, sob o modelo
gaussiano ajustado. São condicionais a parâmetros/ordem estimados e não incluem
incerteza da seleção. Registram-se cobertura e largura média por horizonte/janela.
Nenhum intervalo ML ou baseline é fabricado. Documentação do
[statsmodels](https://www.statsmodels.org/v0.14.0/generated/statsmodels.tsa.statespace.sarimax.SARIMAXResults.get_forecast.html).

## Comparação com incerteza

ICs de 95%: 1.000 reamostragens por bootstrap circular em blocos, seed=42.
Comprimento do bloco = min(n, max(lead máximo, ceil(n^(1/3)))). As diferenças
MAE/RMSE são **pareadas por origem** e reamostradas conjuntamente. Δ negativo
favorece ML. ICs pressupõem estabilidade aproximada das perdas; mudanças de regime
e amostra pequena tornam sua interpretação frágil. IC de dois modelos separados
não substitui o IC da diferença pareada. Não se ajustam esses ICs para multiplicidade.

DM usa diferenças de perda quadrática, variância HAC Newey-West com pesos Bartlett,
defasagem max(lead−1, floor(4(n/100)^(2/9))), limitada a n−2, e correção HLN com
referência t(n−1). Usa `lead`, que pode exceder h pelo atraso de observação.
Não publica p-valores quando n < max(30,5×lead) ou a variância é degenerada.
Aplica Holm à família completa de testes calculada (Ridge/HGB versus ingênuos/SARIMA).
Não se assume que a dependência termina em h−1. Previsões sobrepostas, estimação
recursiva, modelos aninhados, seleção e não estacionariedade limitam a inferência.
DM é exploratório; não é um certificado universal de superioridade.

Referências: [Diebold–Mariano (1995)](https://doi.org/10.1080/07350015.1995.10524599),
[Harvey–Leybourne–Newbold (1997)](https://doi.org/10.1016/S0169-2070(96)00719-4),
[validação temporal sklearn](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.TimeSeriesSplit.html),
[HistGradientBoosting](https://scikit-learn.org/stable/modules/generated/sklearn.ensemble.HistGradientBoostingRegressor.html).

## Heterogeneidade

Períodos fixos de avaliação: até 2019, 2020–2022, desde 2023. Regime alto: inflação
composta dos últimos 12 meses conhecidos na origem acima de 6%; regime baixo:
demais origens. Limiar descritivo fixo, sem interpretação como meta oficial.
O regime usa apenas a informação da origem e nunca o erro futuro. Publicam-se
n, MAE e RMSE por segmento, sem seleção posterior de grupos vencedores.
Os tamanhos variam entre horizontes e grupos. As diferenças são descritivas e
não identificam efeitos causais; versões atuais limitam também a classificação
histórica de regimes no modo experimental.
