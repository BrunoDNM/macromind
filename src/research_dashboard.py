"""Streamlit view over the same persisted experiments exposed by the API."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st
from sqlalchemy.exc import SQLAlchemyError

from src.experiments import execute_experiment
from src.research import ResearchConfig
from src.store import ResearchStore, make_engine


def render():
    st.subheader("Pesquisa reproduzível")
    st.caption(
        "Alvo: IPCA mensal (%). Horizonte = mês-alvo menos mês da origem. MAE/RMSE em pontos percentuais."
    )
    try:
        store = ResearchStore(make_engine())
        snapshots = store.list_snapshots("ipca")
        existing = store.list_experiments()
    except (RuntimeError, SQLAlchemyError, ValueError):
        from src.archive import ReportArchive

        store = ReportArchive()
        snapshots = []
        existing = store.list_experiments()
        st.info(
            "Visualização dos relatórios locais. Para executar novas pesquisas, configure a conexão com o banco conforme TECHNICAL.md."
        )
    with st.expander("Executar novo experimento"):
        if not snapshots:
            st.info(
                "Nenhum snapshot IPCA no banco. Use python -m src.cli collect e ingest."
            )
        else:
            options = {
                row["id"]: f"{row['created_at']} · {row['id'][:12]}"
                for row in snapshots
            }
            snapshot_id = st.selectbox(
                "Snapshot IPCA", list(options), format_func=options.get
            )
            mode = st.selectbox(
                "Informação disponível", ["strict", "experimental_latest_vintage"]
            )
            if mode == "strict":
                st.caption(
                    "Exige vintages com disponibilidade anterior a cada origem; coleta atual não reconstrói o passado."
                )
            else:
                st.warning(
                    "Experimental: usa a versão atual e supõe IPCA disponível após um mês. Não comprova desempenho em tempo real."
                )
            origins = st.number_input(
                "Origens de teste", min_value=1, max_value=120, value=60
            )
            horizons = st.multiselect(
                "Horizontes (meses)", [1, 3, 6], default=[1, 3, 6]
            )
            windows = st.multiselect(
                "Janelas (meses)",
                ["expanding", "60", "120"],
                default=["expanding", "60", "120"],
            )
            if st.button("Executar pesquisa", type="primary"):
                config = ResearchConfig(
                    test_origins=int(origins),
                    horizons=tuple(horizons),
                    windows=tuple(
                        None if w == "expanding" else int(w) for w in windows
                    ),
                    information_mode=mode,
                    data_kind=snapshots[list(options).index(snapshot_id)]["manifest"][
                        "data_kind"
                    ],
                )
                try:
                    with st.spinner("Executando rolling-origin e validação interna..."):
                        manifest, _, _ = execute_experiment(store, snapshot_id, config)
                    st.session_state["research_experiment"] = manifest["experiment_id"]
                    st.rerun()
                except (ValueError, SQLAlchemyError) as exc:
                    st.error(f"Pesquisa não executada: {exc}")
    if not existing:
        st.info("Execute um experimento para comparar os modelos.")
        return
    ids = [row["id"] for row in existing]
    selected = st.session_state.get("research_experiment", ids[0])
    selected = st.selectbox(
        "Experimento salvo",
        ids,
        index=ids.index(selected) if selected in ids else 0,
        format_func=lambda v: v[:16],
    )
    manifest = store.experiment(selected)["manifest"]
    cfg = manifest["config"]
    st.write(
        f"**Dados:** {cfg['data_kind']} · **Informação:** {cfg['information_mode']} · **Previsões:** {'experimentais' if cfg['information_mode'] != 'strict' else cfg['data_kind']}"
    )
    if cfg["information_mode"] != "strict":
        st.warning(
            "Sem vintages históricos verificados. Estes resultados são uma comparação retrospectiva experimental."
        )
    with st.expander("Configuração, versões e procedência"):
        st.json(manifest)
    predictions = pd.DataFrame(store.results(selected, limit=10000))
    metrics = pd.DataFrame(store.results(selected, "metrics"))
    horizon = st.selectbox("Horizonte exibido", sorted(metrics.horizon.unique()))
    window = st.selectbox("Janela exibida", sorted(metrics.window.unique()))
    display = metrics.loc[
        (metrics.horizon == horizon) & (metrics.window == window)
    ].sort_values("mae")
    st.dataframe(display, hide_index=True, width="stretch")
    if not predictions.empty:
        subset = predictions.loc[
            (predictions.horizon == horizon) & (predictions.window == window)
        ].copy()
        subset["date"] = pd.to_datetime(subset.date)
        actual = (
            subset.drop_duplicates("date")[["date", "actual"]]
            .rename(columns={"actual": "value"})
            .assign(model="Observado")
        )
        forecast = subset[["date", "model", "forecast"]].rename(
            columns={"forecast": "value"}
        )
        chart = pd.concat([actual, forecast]).sort_values("date")
        st.plotly_chart(
            px.line(
                chart,
                x="date",
                y="value",
                color="model",
                labels={"value": "IPCA mensal (%)"},
            ),
            width="stretch",
        )
    else:
        st.info(
            "Este arquivo público contém métricas agregadas. Reproduza o experimento para ver previsões por origem."
        )
    st.caption(
        "ICs bootstrap e DM são exploratórios. Intervalos SARIMA condicionam ao modelo ajustado. Heterogeneidade não identifica causalidade."
    )
    for kind in ("comparisons", "heterogeneity"):
        with st.expander(kind):
            st.dataframe(pd.DataFrame(store.results(selected, kind)), hide_index=True)
    if not predictions.empty:
        st.download_button(
            "Baixar previsões CSV",
            predictions.to_csv(index=False).encode(),
            "predictions.csv",
            "text/csv",
        )
    st.download_button(
        "Baixar métricas CSV",
        metrics.to_csv(index=False).encode(),
        "metrics.csv",
        "text/csv",
    )
