# Protocolo dos experimentos

Definição feita antes de inspecionar o ranking de resultados, durante esta auditoria.
Não é um pré-registro externo. Nenhum regime ou parâmetro foi escolhido a partir
das vitórias de ML no teste externo.

## E1 — Comparação principal

- Série: IPCA mensal SGS 433, coleta oficial de 05/11/2026 no fuso de São Paulo
  (os arquivos podem ter 06/11 no nome, pois registram UTC).
- Recorte solicitado: 01/01/2000–05/11/2026; apenas observações efetivamente retornadas.
- 96 origens mensais finais com alvo observável em todos os horizontes.
- h ∈ {1,3,6}; janelas expansiva, 60 e 120 meses.
- Cinco modelos e grades descritos em `METHODOLOGY.md`.
- Informação: `experimental_latest_vintage`, atraso assumido de um mês.
- Dados reais oficiais; previsões experimentais. Não se usa a fixture sintética.
- Sem indicadores externos nesta comparação controlada univariada.
- Seed=42; duas origens internas por ajuste; IC SARIMA=90%; bootstrap=1.000.
- Não reduzir amostra de um modelo se ele falhar: corrigir o problema numérico
  ou documentar o experimento como não concluído.

Comando (após migração e ingestão do snapshot):

```bash
python -m src.cli run --snapshot-id "$IPCA_SNAPSHOT_ID" \
  --origins 96 --windows expanding 60 120 --horizons 1 3 6 \
  --information-mode experimental_latest_vintage
```

Identidade: SHA-256 da configuração, série normalizada, snapshot, código dos
módulos/migrações e ambiente numérico. Modo estrito também inclui hash do ledger
de vintages. Manifest guarda versões completas, plataforma e fonte. A identidade
não depende do horário da execução. Repetir uma identidade e obter previsões
diferentes provoca erro, em vez de sobrescrever silenciosamente o experimento.

Saídas: `reports/<id>/predictions.csv`, `metrics.csv`, `comparisons.csv`,
`heterogeneity.csv`, `manifest.json`, `RESULTS.md` e gráficos PNG. Os CSVs conservam
17 algarismos significativos. O comando `verify` verifica hashes e recalcula
MAE/RMSE independentemente das métricas armazenadas:

```bash
python -m src.cli verify reports/<id>
```

## E2 — Validação em tempo real

O modo `strict` é o padrão da API e do CLI. Na ausência de vintages históricos
autenticados, **deve falhar**, sem produzir evidência científica fictícia.
Os snapshots coletados agora só se tornam elegíveis na sua coleta. O teste desse
bloqueio é parte da suíte; a comparação real em tempo real fica pendente até
existirem vintages e datas de disponibilidade confiáveis para os períodos internos
e externos. As coletas armazenadas permitem construir esse histórico daqui em diante.

## E0 — Verificações de engenharia

A primeira execução E1 foi interrompida por não convergência do SARIMA na origem
out/2024, h=1, janela expansiva. O log foi preservado em
`reports/E1-attempt1.log`. Acrescentou-se uma regra uniforme de até 500 iterações
L-BFGS e nova tentativa Powell da mesma especificação quando necessário, baseada
somente no treino. A amostra, grades, alvos e janelas não foram alterados para
favorecer um resultado. A avaliação inteira foi reiniciada com essa correção.

Há smoke tests com dados oficiais e fixtures sintéticas para alinhamento, atraso
de publicação, revisões posteriores, tuning interno, finitude, precisão MySQL,
API, migrações e geração de artefatos. Smoke tests de uma origem não permitem
conclusões científicas. Testes MySQL usam uma base isolada via `TEST_MYSQL_URL`.
Na ausência dessa variável, somente esses casos são explicitamente pulados.

Os resultados efetivamente verificados e suas limitações constam de `RESULTS.md`
e `VALIDATION.md`, não de números antecipados neste protocolo.
