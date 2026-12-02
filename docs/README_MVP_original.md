# MacroMind

MVP de Data Science para prever a **inflação mensal brasileira (IPCA)** com dados
reais do Banco Central, validação temporal e um dashboard interativo em Streamlit.

O projeto compara três abordagens de previsão **um mês à frente**:

1. **Ingênuo**: o próximo mês repete o último IPCA observado.
2. **Ridge**: regressão linear regularizada usando 12 defasagens da própria série.
3. **ARIMA(1, 1, 1)**: modelo autoregressivo integrado de média móvel via
   `statsmodels`.

O objetivo é ser simples, executável e verificável — não uma plataforma de
produção. Nenhuma observação econômica é inventada, imputada ou simulada no
dashboard.

---

## 1. Requisitos

- Python **3.11+**
- Acesso à internet na primeira coleta (ou um CSV local)
- macOS, Linux ou Windows

Dependências principais: `pandas`, `NumPy`, `scikit-learn`, `statsmodels`,
`Streamlit`, `Plotly`, `requests`, `SQLite` (biblioteca padrão) e `pytest`.

## 2. Instalação e execução

Na raiz do projeto:

```bash
python3.11 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

O Streamlit abrirá uma interface em `http://localhost:8501`.

Para executar os testes:

```bash
pytest
```

Ou, sem ativar o ambiente:

```bash
.venv/bin/python -m pytest
```

A entrega foi validada com Python 3.11 e 3.12.

## 3. Dados

### Fonte

- Série **433** do Sistema Gerenciador de Séries Temporais (SGS) do Banco Central
  do Brasil.
- Endpoint: `https://api.bcb.gov.br/dados/serie/bcdata.sgs.433/dados?formato=json`
- Unidade: **variação mensal do IPCA em percentual** (ex.: `0.45` significa
  0,45% no mês). Não é a inflação acumulada em 12 meses.

### Armazenamento e cache

Os dados são normalizados para o primeiro dia de cada mês, ordenados
cronologicamente e gravados em SQLite em `data/macromind.db` (criado
automaticamente). A aplicação:

- reutiliza o cache por **24 horas**, sem fazer downloads desnecessários;
- permite atualização manual pela API;
- se a API falhar, usa o cache existente e mostra um aviso;
- se não houver cache nem API, interrompe com erro claro e oferece importação
  por CSV;
- não substitui automaticamente um CSV importado pelo usuário (a atualização
  pela API precisa ser explícita);
- rejeita meses duplicados, datas inválidas e lacunas mensais. Não preenche
  meses ausentes.

O banco é estado local e está no `.gitignore`. Nesta cópia de trabalho ele já foi
populado com uma coleta real da API para permitir uso offline imediato. Em uma
instalação limpa, a primeira carga consulta o Banco Central.

### Importação por CSV

No dashboard, use **“Importar série por CSV”**. O arquivo deve:

- ter uma coluna de data (`data`, `date`, `mes`, `periodo`, `competencia` ou
  `data_referencia`);
- ter uma coluna de inflação (`ipca`, `valor`, `value`, `inflacao`,
  `inflacao_mensal` ou `ipca_mensal`);
- conter **meses consecutivos**, sem duplicidade nem lacunas;
- expressar o IPCA mensal em **percentual**, não em fração.

Exemplo apenas de formato — substitua os campos pelos dados reais:

```csv
data;ipca
<AAAA-MM-DD>;<valor percentual>
```

Datas aceitas incluem `01/03/2024`, `2024-03-01`, `03/2024`, `2024-03` e
`202403`. Separador e decimal são detectados: arquivos com `;` e vírgula decimal
funcionam. A importação substitui a série local anterior.

## 4. Modelagem e prevenção de vazamento temporal

### Preparação

Para prever o mês `t`, o Ridge usa somente `IPCA(t-1)` até `IPCA(t-12)`. O alvo
é `IPCA(t)`. A rotina de criação das defasagens está em `src/features.py`.

### Divisão treino/teste

- A série é ordenada por data.
- O teste é sempre o **bloco final** de meses.
- Não há amostragem aleatória nem `shuffle`.
- O período mínimo de treino é 36 meses.
- No dashboard, o usuário seleciona o intervalo histórico e o número de meses
  de teste (3 a 24).

### Backtesting com janela expansiva

Para cada mês do bloco de teste:

1. todos os modelos são reajustados usando **apenas** as observações anteriores
   ao mês-alvo;
2. é gerada uma previsão de um passo à frente;
3. a previsão é comparada com o valor observado;
4. na origem seguinte, o treino cresce em um mês.

São calculados:

- **MAE** — erro absoluto médio, em pontos percentuais;
- **RMSE** — raiz do erro quadrático médio, em pontos percentuais.

A previsão para o mês seguinte ao fim da série é gerada separadamente, treinando
com todo o histórico selecionado. Ela é exibida como **previsão**, nunca como
valor observado.

## 5. Dashboard

O painel permite:

- selecionar o intervalo histórico com datas inicial e final;
- escolher quantos meses finais serão usados no backtest;
- atualizar os dados pela API do BCB;
- importar um CSV;
- executar a análise por um botão explícito;
- visualizar o histórico da inflação;
- comparar as previsões dos três modelos para o próximo mês;
- comparar previsões retrospectivas com os valores reais;
- consultar a tabela de MAE/RMSE;
- baixar a série e os resultados em CSV.

Os resultados exibidos ficam vinculados à assinatura dos dados e dos parâmetros.
Se o intervalo, o teste ou a série mudarem, o painel pede uma nova execução em
vez de mostrar resultados antigos como se fossem atuais.

## 6. Estrutura do projeto

```text
MacroMind/
├── app.py                    # dashboard Streamlit
├── src/
│   ├── __init__.py
│   ├── data.py               # API SGS, CSV, normalização e cache
│   ├── database.py           # persistência SQLite e metadados
│   ├── features.py           # validação, defasagens e split temporal
│   ├── models.py             # ingênuo, Ridge e ARIMA
│   └── backtesting.py        # walk-forward, métricas e previsão final
├── tests/
│   ├── conftest.py
│   ├── test_database.py
│   ├── test_data.py
│   ├── test_features.py
│   ├── test_leakage.py
│   ├── test_models.py
│   └── test_backtesting.py
├── data/                     # banco local gerado em tempo de execução
├── requirements.txt
├── pytest.ini
└── README.md
```

## 7. Testes

A suíte cobre, entre outros pontos:

- padronização de datas e ordenação cronológica;
- rejeição de duplicidades e lacunas;
- parsing de CSV com separador e decimal brasileiros;
- uso do cache e fallback quando a API falha;
- persistência SQLite;
- alinhamento das defasagens sem usar o alvo ou o futuro;
- divisão treino/teste estritamente cronológica;
- backtest em que cada previsão é ajustada somente com dados anteriores;
- rejeição de previsões inválidas (NaN/infinitas);
- cálculo de MAE e RMSE;
- formato da previsão do mês seguinte.

As séries usadas nos testes são **sintéticas**, criadas exclusivamente para
validar o código. Elas não representam observações econômicas reais.

## 8. Limitações

- Modelos univariados, apenas com defasagens do IPCA.
- Horizonte de apenas um mês; não há previsão de trajetória longa.
- Sem intervalos de confiança no dashboard.
- Hiperparâmetros fixos, sem seleção usando o conjunto de teste.
- O backtest mede desempenho histórico de um passo; não garante desempenho
  futuro.
- A disponibilidade e a revisão dos dados dependem do Banco Central.
- O foco é um MVP local, não uma aplicação multiusuário ou de produção.

## 9. Solução de problemas

**“Não há dados”**
Use o importador de CSV na própria tela de erro ou verifique sua conexão e
clique em “Atualizar pela API do BCB”. A aplicação não gera previsões sem uma
série real.

**Intervalo curto demais**
São necessários pelo menos 39 meses no intervalo (36 de treino e 3 de teste).
O padrão é usar os últimos 120 meses, com 12 meses de teste.

**A API do BCB está lenta ou indisponível**
O cache local é usado automaticamente. Se ele não existir, importe o CSV da
série 433.

**`streamlit: command not found`**
Ative o ambiente virtual antes de executar ou use `.venv/bin/streamlit run app.py`.

---

Dados: Banco Central do Brasil — SGS 433 (IPCA mensal).
