# Síntese científica verificada — 06/11/2026

Foram calculadas **4.320 previsões**: 96 origens × três janelas × três horizontes ×
cinco modelos. O recálculo independente das **45 linhas de métricas** a partir dos
CSVs teve diferença máxima **0,0**; os hashes dos artefatos foram conferidos.

**Não há evidência de superioridade geral do HGB sobre o SARIMA.** HGB teve menor
MAE em 4 de 9 comparações janela/horizonte contra SARIMA. Apenas uma
apresentou IC bootstrap pareado de ΔMAE inteiramente negativo: janela 120, h=1,
ΔMAE = −0,0307 p.p., IC95% [−0,0570; −0,0032]. O DM dessa comparação, sobre perdas
quadráticas e com ajuste de Holm, teve p=0,1593; não rejeita igualdade a 5%.
Os dois procedimentos avaliam perdas diferentes e não fornecem conclusões idênticas.
Ridge teve o menor MAE em cinco das nove combinações, HGB em três e SARIMA em uma.
São rankings descritivos, sem inferência universal de superioridade.

A heterogeneidade também é material. Na janela expansiva, h=1, o MAE HGB foi
0,4551 p.p. em 2020–2022 (n=36) e 0,2109 desde 2023 (n=40). Para SARIMA, os valores
foram 0,4230 e 0,2124. No regime de inflação passada acima de 6%, HGB teve MAE
0,4716 (n=20), versus 0,2967 nos demais meses (n=76); SARIMA teve 0,4532 e 0,2933.
Esses grupos são descritivos; não permitem atribuir causalidade ou presumir
estabilidade futura. Ver os demais horizontes e janelas no CSV de heterogeneidade.

**Limitação central:** os dados são reais oficiais, mas as previsões históricas
são experimentais com versões atuais e atraso de publicação assumido. Não foi
comprovado desempenho em tempo real. O modo estrito bloqueia essa alegação sem
vintages históricos confiáveis. Indicadores externos não entraram nesta comparação.

- [Artefatos e manifest](reports/efe4254d61ffe1f0d511d94e59561cde717f71b42ff7f71f30aa17f0df708350/manifest.json)
- As previsões por origem podem ser regeneradas conforme o [guia técnico](TECHNICAL.md#acquire-and-reproduce).
- [Métricas](reports/efe4254d61ffe1f0d511d94e59561cde717f71b42ff7f71f30aa17f0df708350/metrics.csv)
- [Diferenças pareadas e DM](reports/efe4254d61ffe1f0d511d94e59561cde717f71b42ff7f71f30aa17f0df708350/comparisons.csv)
- [Heterogeneidade](reports/efe4254d61ffe1f0d511d94e59561cde717f71b42ff7f71f30aa17f0df708350/heterogeneity.csv)
- [Validações de engenharia](VALIDATION.md)

---

# Resultados calculados — MacroMind

Experimento `efe4254d61ffe1f0d511d94e59561cde717f71b42ff7f71f30aa17f0df708350`. Informação: **experimental_latest_vintage**.
Dados: **real**; previsões históricas experimentais quando faltam vintages.
Alvo: **variação mensal do IPCA**, em %, avaliada em p.p.; h=1/3/6 indica distância
do mês da origem ao mês-alvo. Não é inflação acumulada no horizonte nem em 12 meses.

## Hipótese e evidência

Hipótese: ML supera baselines econométricos fora da amostra. HGB teve menor MAE
em **22 de 27** comparações predefinidas (cada janela/horizonte/baseline).
Em **15** dessas comparações o IC bootstrap pareado de 95% de ΔMAE ficou
inteiramente abaixo de zero. Essas contagens não são testes independentes.
Não se conclui superioridade geral ou causalidade; o protocolo com vintages atuais
não demonstra desempenho em tempo real. Ver `comparisons.csv` para diferenças
pareadas, ICs, DM exploratório e ajuste de Holm sobre toda a família calculada.

## Métricas por horizonte e janela

| window | horizon | model | n | mae | rmse | mae_low | mae_high | coverage |
|---|---|---|---|---|---|---|---|---|
| expanding | 1 | hgb | 96 | 0.3332 | 0.4358 | 0.2677 | 0.4090 | nan |
| expanding | 1 | naive | 96 | 0.3860 | 0.4910 | 0.3158 | 0.4564 | nan |
| expanding | 1 | ridge | 96 | 0.3120 | 0.4024 | 0.2563 | 0.3739 | nan |
| expanding | 1 | sarima | 96 | 0.3266 | 0.4240 | 0.2652 | 0.3999 | 0.8333 |
| expanding | 1 | seasonal_naive | 96 | 0.4117 | 0.5402 | 0.3295 | 0.4933 | nan |
| expanding | 3 | hgb | 96 | 0.3096 | 0.4065 | 0.2491 | 0.3778 | nan |
| expanding | 3 | naive | 96 | 0.4327 | 0.5762 | 0.3651 | 0.5096 | nan |
| expanding | 3 | ridge | 96 | 0.3024 | 0.3967 | 0.2452 | 0.3691 | nan |
| expanding | 3 | sarima | 96 | 0.3071 | 0.4106 | 0.2477 | 0.3763 | 0.8646 |
| expanding | 3 | seasonal_naive | 96 | 0.3994 | 0.5194 | 0.3184 | 0.4924 | nan |
| expanding | 6 | hgb | 96 | 0.3174 | 0.4146 | 0.2497 | 0.4032 | nan |
| expanding | 6 | naive | 96 | 0.4324 | 0.5684 | 0.3506 | 0.5298 | nan |
| expanding | 6 | ridge | 96 | 0.3017 | 0.3870 | 0.2469 | 0.3643 | nan |
| expanding | 6 | sarima | 96 | 0.3154 | 0.4073 | 0.2567 | 0.3784 | 0.8542 |
| expanding | 6 | seasonal_naive | 96 | 0.3999 | 0.5195 | 0.3103 | 0.4994 | nan |
| rolling_120 | 1 | hgb | 96 | 0.2997 | 0.3888 | 0.2456 | 0.3506 | nan |
| rolling_120 | 1 | naive | 96 | 0.3860 | 0.4910 | 0.3163 | 0.4624 | nan |
| rolling_120 | 1 | ridge | 96 | 0.3170 | 0.4169 | 0.2511 | 0.3831 | nan |
| rolling_120 | 1 | sarima | 96 | 0.3304 | 0.4281 | 0.2747 | 0.4000 | 0.8125 |
| rolling_120 | 1 | seasonal_naive | 96 | 0.4117 | 0.5402 | 0.3288 | 0.5049 | nan |
| rolling_120 | 3 | hgb | 96 | 0.3118 | 0.4160 | 0.2516 | 0.3759 | nan |
| rolling_120 | 3 | naive | 96 | 0.4327 | 0.5762 | 0.3613 | 0.5169 | nan |
| rolling_120 | 3 | ridge | 96 | 0.3010 | 0.3972 | 0.2414 | 0.3676 | nan |
| rolling_120 | 3 | sarima | 96 | 0.3120 | 0.4108 | 0.2575 | 0.3741 | 0.8333 |
| rolling_120 | 3 | seasonal_naive | 96 | 0.3994 | 0.5194 | 0.3155 | 0.4980 | nan |
| rolling_120 | 6 | hgb | 96 | 0.3446 | 0.4577 | 0.2721 | 0.4236 | nan |
| rolling_120 | 6 | naive | 96 | 0.4324 | 0.5684 | 0.3518 | 0.5246 | nan |
| rolling_120 | 6 | ridge | 96 | 0.3015 | 0.3982 | 0.2426 | 0.3701 | nan |
| rolling_120 | 6 | sarima | 96 | 0.3197 | 0.4125 | 0.2585 | 0.3841 | 0.8229 |
| rolling_120 | 6 | seasonal_naive | 96 | 0.3999 | 0.5195 | 0.3099 | 0.5035 | nan |
| rolling_60 | 1 | hgb | 96 | 0.3157 | 0.4437 | 0.2483 | 0.3977 | nan |
| rolling_60 | 1 | naive | 96 | 0.3860 | 0.4910 | 0.3180 | 0.4561 | nan |
| rolling_60 | 1 | ridge | 96 | 0.3350 | 0.4510 | 0.2609 | 0.4254 | nan |
| rolling_60 | 1 | sarima | 96 | 0.3413 | 0.4473 | 0.2735 | 0.4121 | 0.8229 |
| rolling_60 | 1 | seasonal_naive | 96 | 0.4117 | 0.5402 | 0.3312 | 0.5031 | nan |
| rolling_60 | 3 | hgb | 96 | 0.3310 | 0.4637 | 0.2496 | 0.4241 | nan |
| rolling_60 | 3 | naive | 96 | 0.4327 | 0.5762 | 0.3596 | 0.5200 | nan |
| rolling_60 | 3 | ridge | 96 | 0.3445 | 0.4736 | 0.2545 | 0.4448 | nan |
| rolling_60 | 3 | sarima | 96 | 0.3317 | 0.4336 | 0.2683 | 0.4042 | 0.8438 |
| rolling_60 | 3 | seasonal_naive | 96 | 0.3994 | 0.5194 | 0.3153 | 0.5012 | nan |
| rolling_60 | 6 | hgb | 96 | 0.3698 | 0.4959 | 0.2801 | 0.4788 | nan |
| rolling_60 | 6 | naive | 96 | 0.4324 | 0.5684 | 0.3490 | 0.5311 | nan |
| rolling_60 | 6 | ridge | 96 | 0.3569 | 0.4767 | 0.2671 | 0.4538 | nan |
| rolling_60 | 6 | sarima | 96 | 0.3319 | 0.4316 | 0.2619 | 0.4150 | 0.8125 |
| rolling_60 | 6 | seasonal_naive | 96 | 0.3999 | 0.5195 | 0.3137 | 0.4948 | nan |

![MAE e incerteza](reports/efe4254d61ffe1f0d511d94e59561cde717f71b42ff7f71f30aa17f0df708350/mae.png)

O gráfico com valores observados pode ser regenerado conforme o [guia técnico](TECHNICAL.md#acquire-and-reproduce).

## Heterogeneidade

Períodos fixos: até 2019, 2020–2022, desde 2023. Regime alto = inflação composta
dos últimos 12 meses **conhecidos na origem** acima de 6%, limiar descritivo fixo,
sem interpretação como meta de política. Nenhum regime é escolhido pelo erro futuro.
Tamanhos e métricas em `heterogeneity.csv`; grupos pequenos têm grande incerteza.

O gráfico com valores observados pode ser regenerado conforme o [guia técnico](TECHNICAL.md#acquire-and-reproduce).

## Limitações e reprodução

- Todos os modelos usam a mesma história de IPCA por origem/janela; externos não entraram nesta comparação.
- Intervalos SARIMA são condicionais gaussianos de 90%, sujeitos a má especificação; cobertura empírica não garante calibração.
- ICs bootstrap em blocos circulares são exploratórios, dependem de estacionariedade aproximada das perdas e do bloco escolhido.
- DM usa perdas quadráticas, HAC Bartlett, correção HLN e não publica p-valores para n < max(30, 5 × lead).
- Não há identificação causal nem evidência de estabilidade fora destes períodos.
- `manifest.json` registra configuração, versões, hashes, fonte e limitações.
- `predictions.csv` contém origens, treino, alvos, parâmetros, folds internos e avisos.
