# Fontes e inventário dos dados

Inventário gerado dos snapshots efetivamente coletados em 05/11/2026 (São Paulo).
Instantes e nomes de arquivo usam UTC. Não foram inferidas datas históricas de divulgação.

| Indicador | Unidade | Frequência / agregação | Meses | Período retornado |
|---|---|---|---|---|
| [IPCA mensal](https://www3.bcb.gov.br/sgspub/consultarvalores/consultarValoresSeries.do?method=consultarSeries&series=433) | % monthly | monthly | 321 | 2000-01 a 2026-09 |
| [Selic acumulada no mês](https://www3.bcb.gov.br/sgspub/consultarvalores/consultarValoresSeries.do?method=consultarSeries&series=4390) | % monthly | monthly | 322 | 2000-01 a 2026-10 |
| [USD venda, média mensal](https://www3.bcb.gov.br/sgspub/consultarvalores/consultarValoresSeries.do?method=consultarSeries&series=3698) | BRL/USD | monthly | 322 | 2000-01 a 2026-10 |
| [IBC-Br sem ajuste sazonal](https://www3.bcb.gov.br/sgspub/consultarvalores/consultarValoresSeries.do?method=consultarSeries&series=24363) | index; base conforme metadados SGS | monthly | 284 | 2003-01 a 2026-08 |
| [Focus mediana IPCA próximos 12 meses, não suavizada, base 0](https://dadosabertos.bcb.gov.br/dataset/expectativas-mercado) | % next 12 months | daily survey; monthly last survey | 300 | 2001-11 a 2026-10 |
| [Brent Europe (EIA via Federal Reserve FRED)](https://fred.stlouisfed.org/series/DCOILBRENTEU) | USD/barrel | daily; monthly mean | 322 | 2000-01 a 2026-10 |

## Metadados e disponibilidade

Cada manifest registra URL da fonte, URL da consulta com parâmetros, unidade, frequência,
`retrieved_at`, `release_at`, base de disponibilidade e hashes do CSV e conteúdo bruto.
`source_last_modified` é preservado nas novas coletas quando o servidor o oferece;
não é usado como substituto de divulgação por observação. Nas coletas desta entrega,
**release_at é desconhecida (null)**; `available_at = retrieved_at`.

IBC-Br: unidade índice; a base numérica não pôde ser confirmada pela página de metadados
na auditoria (iframe oficial retornou erro). Não se supõe uma base nem se usa a série
como regressor. O indicador é sem ajuste sazonal; revisões continuam uma limitação.

Selic SGS 4390 é acumulada mensal, não meta Selic anualizada. Câmbio SGS 3698 é
média mensal de venda em BRL/USD, não fechamento. Mês corrente incompleto é excluído.
Focus é mediana das expectativas das instituições, não previsão do Banco Central;
não suavizada, baseCalculo=0, última pesquisa do mês. Brent é EIA via FRED, média
mensal dos dias disponíveis, sem imputar finais de semana ou feriados.

As primeiras datas retornadas variam entre fontes; não se cria interseção artificial
nem se preenchem meses ausentes. O conteúdo bruto Focus conserva as pesquisas diárias
e páginas completas. A interface Olinda exige espaços codificados como `%20` nos filtros.

## Procedência e limites

Os seis downloads oficiais foram efetuados e verificados por HTTP e hash. Isso comprova
a origem da coleta atual, não o histórico de revisões. Nenhum desses snapshots permite
um backtest histórico estrito anterior à coleta. Para isso seriam necessários valores
e versões autenticados, com disponibilidade comprovada em cada origem.

O experimento principal é univariado: os externos estão disponíveis no armazenamento,
mas sua contribuição preditiva não foi estimada. Não se atribui causalidade a eles.

Fixtures dos testes são simuladas e identificadas como tal. CSVs do usuário no MVP
têm procedência não verificada. O cache antigo permanece separado dos snapshots auditáveis.

## Snapshots incluídos

- **ipca**: [ipca-20261106T000228172519-2b8ba88ba7c9.json](reports/source-provenance/ipca-20261106T000228172519-2b8ba88ba7c9.json), ID `eba77c87de9c8c44eccd844e6bf3d48424c9e6fa044a768f68e72726b82c53a8`, coleta `2026-11-06T00:02:28.172519+00:00`.
- **selic**: [selic-20261106T000924097568-6d924d31395b.json](reports/source-provenance/selic-20261106T000924097568-6d924d31395b.json), ID `53dec2a541a5936028142358160a252303b854b43b634ddd841672e27b75d5e1`, coleta `2026-11-06T00:09:24.097568+00:00`.
- **fx**: [fx-20261106T000228518755-b14344731d9a.json](reports/source-provenance/fx-20261106T000228518755-b14344731d9a.json), ID `152001e2974f07309aed215a95a00a302609206014f09c29f46a4200b716c900`, coleta `2026-11-06T00:02:28.518755+00:00`.
- **ibc_br**: [ibc_br-20261106T000228658828-29387d678f1c.json](reports/source-provenance/ibc_br-20261106T000228658828-29387d678f1c.json), ID `b36442e54fb6379996d1bb25d5770ee737a212b70ac552fc0cfa182e598f49d3`, coleta `2026-11-06T00:02:28.658828+00:00`.
- **focus_ipca12**: [focus_ipca12-20261106T000451048817-60fc485003bd.json](reports/source-provenance/focus_ipca12-20261106T000451048817-60fc485003bd.json), ID `019615ac6fdde139d5016103866cb852cb154ff8f1032a9c0b61bf84f157161e`, coleta `2026-11-06T00:04:51.048817+00:00`.
- **brent**: [brent-20261106T000451475087-b30cdc14ddae.json](reports/source-provenance/brent-20261106T000451475087-b30cdc14ddae.json), ID `97d96b8e3e350bbf4aefcc7220baad5e7a29ff8f9c56f34d645ff3420b690ebc`, coleta `2026-11-06T00:04:51.475087+00:00`.
