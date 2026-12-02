"""Generate figures and narrative strictly from computed forecasts."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path

os.environ.setdefault(
    "MPLCONFIGDIR", str(Path(tempfile.gettempdir()) / "macromind-matplotlib")
)
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt


def markdown_table(frame, columns):
    def cell(value):
        return f"{value:.4f}" if isinstance(value, float) else str(value)

    return (
        "| "
        + " | ".join(columns)
        + " |\n|"
        + "|".join(["---"] * len(columns))
        + "|\n"
        + "\n".join(
            "| " + " | ".join(cell(row[c]) for c in columns) + " |"
            for _, row in frame.iterrows()
        )
    )


def write_report(directory: Path, manifest, predictions, tables):
    directory.mkdir(parents=True, exist_ok=True)
    hashes = {}
    for name, frame in {"predictions": predictions, **tables}.items():
        path = directory / f"{name}.csv"
        frame.to_csv(
            path,
            index=False,
            float_format="%.17g",
            date_format="%Y-%m-%dT%H:%M:%S.%f%z",
        )
        hashes[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    metrics = tables["metrics"]
    horizons = sorted(metrics.horizon.unique())
    windows = list(metrics.window.unique())
    figure, axes = plt.subplots(
        len(windows), len(horizons), figsize=(13, 3.3 * len(windows)), squeeze=False
    )
    for i, window in enumerate(windows):
        for j, horizon in enumerate(horizons):
            subset = metrics.loc[
                (metrics.window == window) & (metrics.horizon == horizon)
            ].sort_values("mae")
            ax = axes[i, j]
            ax.bar(subset.model.to_numpy(), subset.mae.to_numpy(), color="#2563eb")
            ax.errorbar(
                range(len(subset)),
                subset.mae.to_numpy(),
                yerr=[
                    (subset.mae - subset.mae_low).clip(lower=0).to_numpy(),
                    (subset.mae_high - subset.mae).clip(lower=0).to_numpy(),
                ],
                fmt="none",
                ecolor="#0f172a",
                capsize=3,
            )
            ax.set_title(f"{window} | h={horizon}")
            ax.set_ylabel("MAE (p.p.) / bootstrap 95%")
            ax.tick_params(axis="x", rotation=30)
            ax.grid(axis="y", alpha=0.2)
    figure.suptitle(f"IPCA mensal — {manifest['config']['information_mode']}")
    figure.tight_layout()
    figure.savefig(directory / "mae.png", dpi=150)
    plt.close(figure)
    figure, axes = plt.subplots(
        len(horizons), 1, figsize=(13, 3 * len(horizons)), squeeze=False
    )
    window = windows[0]
    for ax, horizon in zip(axes[:, 0], horizons):
        group = predictions.loc[
            (predictions.window == window) & (predictions.horizon == horizon)
        ].sort_values("date")
        actual = group.drop_duplicates("date")
        ax.plot(
            actual.date, actual.actual, color="black", label="Observado", linewidth=2
        )
        for model, subset in group.groupby("model"):
            ax.plot(subset.date, subset.forecast, label=model, alpha=0.8)
        ax.set_title(f"{window} | h={horizon}")
        ax.set_ylabel("IPCA mensal (%)")
        ax.legend(ncols=3, fontsize=8)
    figure.tight_layout()
    figure.savefig(directory / "forecasts.png", dpi=150)
    plt.close(figure)
    segments = tables["heterogeneity"]
    regime = segments.loc[
        (segments.dimension == "regime") & (segments.window == window)
    ]
    figure, ax = plt.subplots(figsize=(11, 5))
    for (model, segment), group in regime.groupby(["model", "segment"]):
        ax.plot(group.horizon, group.mae, marker="o", label=f"{model}: {segment}")
    ax.set(
        xlabel="Horizonte (meses)",
        ylabel="MAE (p.p.)",
        title="Regimes definidos pelo IPCA conhecido na origem (limiar descritivo 6%)",
    )
    ax.legend(fontsize=7, ncols=2)
    figure.tight_layout()
    figure.savefig(directory / "regimes.png", dpi=150)
    plt.close(figure)
    comparison = tables["comparisons"]
    hgb = (
        comparison.loc[comparison.model.eq("hgb")]
        if not comparison.empty
        else comparison
    )
    improvement = int((hgb.delta_mae < 0).sum()) if len(hgb) else 0
    supported = int((hgb.delta_mae_high < 0).sum()) if len(hgb) else 0
    report = f"""# Resultados calculados — MacroMind

Experimento `{manifest["experiment_id"]}`. Informação: **{manifest["config"]["information_mode"]}**.
Dados: **{manifest["config"]["data_kind"]}**; previsões históricas experimentais quando faltam vintages.
Alvo: **variação mensal do IPCA**, em %, avaliada em p.p.; h=1/3/6 indica distância
do mês da origem ao mês-alvo. Não é inflação acumulada no horizonte nem em 12 meses.

## Hipótese e evidência

Hipótese: ML supera baselines econométricos fora da amostra. HGB teve menor MAE
em **{improvement} de {len(hgb)}** comparações predefinidas (cada janela/horizonte/baseline).
Em **{supported}** dessas comparações o IC bootstrap pareado de 95% de ΔMAE ficou
inteiramente abaixo de zero. Essas contagens não são testes independentes.
Não se conclui superioridade geral ou causalidade; o protocolo com vintages atuais
não demonstra desempenho em tempo real. Ver `comparisons.csv` para diferenças
pareadas, ICs, DM exploratório e ajuste de Holm sobre toda a família calculada.

## Métricas por horizonte e janela

{markdown_table(metrics, ["window", "horizon", "model", "n", "mae", "rmse", "mae_low", "mae_high", "coverage"])}

![MAE e incerteza](mae.png)

![Previsões e observações](forecasts.png)

## Heterogeneidade

Períodos fixos: até 2019, 2020–2022, desde 2023. Regime alto = inflação composta
dos últimos 12 meses **conhecidos na origem** acima de 6%, limiar descritivo fixo,
sem interpretação como meta de política. Nenhum regime é escolhido pelo erro futuro.
Tamanhos e métricas em `heterogeneity.csv`; grupos pequenos têm grande incerteza.

![Regimes](regimes.png)

## Limitações e reprodução

- Todos os modelos usam a mesma história de IPCA por origem/janela; externos não entraram nesta comparação.
- Intervalos SARIMA são condicionais gaussianos de 90%, sujeitos a má especificação; cobertura empírica não garante calibração.
- ICs bootstrap em blocos circulares são exploratórios, dependem de estacionariedade aproximada das perdas e do bloco escolhido.
- DM usa perdas quadráticas, HAC Bartlett, correção HLN e não publica p-valores para n < max(30, 5 × lead).
- Não há identificação causal nem evidência de estabilidade fora destes períodos.
- `manifest.json` registra configuração, versões, hashes, fonte e limitações.
- `predictions.csv` contém origens, treino, alvos, parâmetros, folds internos e avisos.
"""
    (directory / "RESULTS.md").write_text(report)
    for path in directory.iterdir():
        if path.suffix == ".png" or path.name == "RESULTS.md":
            hashes[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    manifest["artifact_sha256"] = hashes
    (directory / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"
    )
