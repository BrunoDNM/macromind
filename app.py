"""Dashboard Streamlit do MacroMind.

Execute com:
    streamlit run app.py
"""

from __future__ import annotations

import hashlib
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src.backtesting import (
    DEFAULT_MIN_TRAIN_OBSERVATIONS,
    BacktestError,
    BacktestResult,
    ForecastResult,
    forecast_next_month,
    run_backtest,
)
from src.data import (
    DEFAULT_DB_PATH,
    SGS_IPCA_URL,
    DataError,
    DataUnavailableError,
    import_csv_to_database,
    load_ipca_data,
)
from src.features import SeriesValidationError, ensure_monthly_series
from src.models import create_models

DB_PATH = Path(DEFAULT_DB_PATH)
MIN_TEST_MONTHS = 3
MAX_TEST_MONTHS = 24
DEFAULT_TEST_MONTHS = 12
MIN_ANALYSIS_OBSERVATIONS = DEFAULT_MIN_TRAIN_OBSERVATIONS + MIN_TEST_MONTHS
MODEL_COLORS = {
    "naive": "#64748b",
    "ridge": "#2563eb",
    "arima": "#0f766e",
}
MODEL_ORDER = ["naive", "ridge", "arima"]
MONTH_NAMES = (
    "jan",
    "fev",
    "mar",
    "abr",
    "mai",
    "jun",
    "jul",
    "ago",
    "set",
    "out",
    "nov",
    "dez",
)


def month_label(value: Any) -> str:
    """Formata um timestamp mensal em português, por exemplo ``set/2026``."""
    timestamp = pd.Timestamp(value)
    return f"{MONTH_NAMES[timestamp.month - 1]}/{timestamp.year}"


def utc_label(value: datetime | None) -> str:
    """Formata um datetime para exibição sucinta em UTC."""
    if value is None:
        return "não informado"
    return value.strftime("%d/%m/%Y %H:%M UTC")


def _series_signature(
    series: pd.Series, test_size: int, source: str
) -> tuple[Any, ...]:
    """Cria uma assinatura dos parâmetros para não exibir resultados obsoletos."""
    hashed = pd.util.hash_pandas_object(series, index=True).to_numpy()
    values_hash = hashlib.sha256(hashed.tobytes()).hexdigest()[:16]
    return (
        "v1",
        series.index[0].isoformat(),
        series.index[-1].isoformat(),
        len(series),
        int(test_size),
        source,
        values_hash,
    )


def _csv_bytes(frame: pd.DataFrame) -> bytes:
    """Exporta CSV compatível com Excel em português."""
    return frame.to_csv(index=False, sep=";", decimal=",").encode("utf-8-sig")


def render_csv_importer(container: Any, key_prefix: str) -> None:
    """Renderiza upload e importação de CSV em qualquer contêiner Streamlit."""
    container.caption(
        "Aceita colunas de data (`data`, `date`, `mes`) e de inflação "
        "(`ipca`, `valor`, `inflacao`). A série deve ser mensal e contínua, "
        "com valores em percentual (por exemplo, 0,45)."
    )
    uploaded = container.file_uploader(
        "Arquivo CSV",
        type=["csv"],
        key=f"{key_prefix}_file",
        help="Datas aceitas: DD/MM/AAAA, AAAA-MM-DD, MM/AAAA ou AAAAMM.",
    )
    if container.button(
        "Importar e usar este CSV",
        key=f"{key_prefix}_button",
        disabled=uploaded is None,
        width="stretch",
    ):
        if uploaded is None:
            return
        try:
            imported = import_csv_to_database(
                uploaded,
                db_path=DB_PATH,
                source_name=uploaded.name,
            )
        except (DataError, OSError) as exc:
            container.error(f"Não foi possível importar o CSV: {exc}")
            return

        st.session_state.pop("analysis", None)
        st.session_state["data_notice"] = (
            f"CSV importado com {len(imported.data)} observações, de "
            f"{month_label(imported.data['date'].min())} a "
            f"{month_label(imported.data['date'].max())}."
        )
        if len(imported.data) < MIN_ANALYSIS_OBSERVATIONS:
            st.session_state["data_warning"] = (
                f"O CSV tem menos de {MIN_ANALYSIS_OBSERVATIONS} meses. "
                "A análise requer dados suficientes para treino e teste."
            )
        st.rerun()


def show_flash_messages() -> None:
    """Mostra mensagens persistidas entre reruns do Streamlit."""
    notice = st.session_state.pop("data_notice", None)
    warning = st.session_state.pop("data_warning", None)
    error = st.session_state.pop("data_error", None)
    if notice:
        st.success(notice)
    if warning:
        st.warning(warning)
    if error:
        st.error(error)


def history_figure(series: pd.Series) -> go.Figure:
    """Cria o gráfico do histórico mensal selecionado."""
    fig = go.Figure(
        go.Scatter(
            x=series.index,
            y=series.to_numpy(),
            mode="lines",
            name="IPCA mensal",
            line={"color": "#1d4ed8", "width": 2.2},
            fill="tozeroy",
            fillcolor="rgba(29, 78, 216, 0.08)",
            hovertemplate="%{x|%m/%Y}<br>IPCA: %{y:.2f}%<extra></extra>",
        )
    )
    fig.add_hline(y=0, line_dash="dot", line_color="#94a3b8", line_width=1)
    fig.update_layout(
        template="plotly_white",
        height=390,
        margin={"l": 12, "r": 12, "t": 20, "b": 12},
        xaxis={"title": None, "tickformat": "%m/%Y", "showgrid": False},
        yaxis={
            "title": "Variação mensal (%)",
            "zeroline": False,
            "gridcolor": "#e2e8f0",
        },
        showlegend=False,
        hovermode="x unified",
    )
    return fig


def forecast_figure(forecast: ForecastResult) -> go.Figure:
    """Compara visualmente as previsões dos três modelos."""
    frame = forecast.forecasts.set_index("model").reindex(MODEL_ORDER).reset_index()
    colors = [MODEL_COLORS.get(key, "#334155") for key in frame["model"]]
    fig = go.Figure(
        go.Bar(
            x=frame["model_label"],
            y=frame["forecast"],
            marker_color=colors,
            text=[f"{value:.2f}%" for value in frame["forecast"]],
            textposition="outside",
            hovertemplate="%{x}<br>Previsão: %{y:.2f}%<extra></extra>",
        )
    )
    fig.add_hline(y=0, line_color="#94a3b8", line_width=1)
    fig.update_layout(
        template="plotly_white",
        height=315,
        margin={"l": 10, "r": 10, "t": 35, "b": 10},
        xaxis={"title": None, "showgrid": False},
        yaxis={"title": "IPCA previsto (%)", "zeroline": False, "gridcolor": "#e2e8f0"},
        showlegend=False,
        title={
            "text": f"Previsões para {month_label(forecast.target_date)}",
            "x": 0.01,
        },
    )
    return fig


def backtest_figure(result: BacktestResult) -> go.Figure:
    """Plota valores observados e previsões do backtest ao longo do teste."""
    predictions = result.predictions
    actual = predictions.drop_duplicates("date").sort_values("date")
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=actual["date"],
            y=actual["actual"],
            mode="lines+markers",
            name="IPCA observado",
            line={"color": "#0f172a", "width": 3},
            marker={"size": 6},
            hovertemplate="%{x|%m/%Y}<br>Observado: %{y:.2f}%<extra></extra>",
        )
    )
    for model_key in MODEL_ORDER:
        subset = predictions.loc[predictions["model"] == model_key].sort_values("date")
        if subset.empty:
            continue
        fig.add_trace(
            go.Scatter(
                x=subset["date"],
                y=subset["forecast"],
                mode="lines+markers",
                name=subset["model_label"].iloc[0],
                line={"color": MODEL_COLORS.get(model_key, "#334155"), "width": 2},
                marker={"size": 5},
                hovertemplate="%{x|%m/%Y}<br>Previsão: %{y:.2f}%<extra></extra>",
            )
        )
    fig.add_hline(y=0, line_dash="dot", line_color="#cbd5e1", line_width=1)
    fig.update_layout(
        template="plotly_white",
        height=390,
        margin={"l": 12, "r": 12, "t": 20, "b": 12},
        xaxis={"title": None, "tickformat": "%m/%Y", "showgrid": False},
        yaxis={"title": "IPCA mensal (%)", "zeroline": False, "gridcolor": "#e2e8f0"},
        legend={"orientation": "h", "yanchor": "bottom", "y": 1.02, "x": 0},
        hovermode="x unified",
    )
    return fig


def render_forecasts(result: BacktestResult, forecast: ForecastResult) -> None:
    """Renderiza cartões, gráfico e nota das previsões futuras."""
    st.subheader("Previsões para o próximo mês")
    st.caption(
        f"Histórico usado até {month_label(forecast.history_end)}. "
        f"Alvo: {month_label(forecast.target_date)}. "
        "Valores previstos não são observações reais."
    )

    ordered = forecast.forecasts.set_index("model").reindex(MODEL_ORDER).reset_index()
    columns = st.columns(3)
    for column, row in zip(columns, ordered.itertuples(index=False)):
        column.metric(label=row.model_label, value=f"{row.forecast:.2f}%")

    st.plotly_chart(forecast_figure(forecast), width="stretch")
    best = result.metrics.iloc[0]
    st.caption(
        f"Referência de desempenho: {best['model_label']} teve o menor MAE no "
        f"backtest ({best['mae']:.3f} p.p.). Isso não garante o melhor resultado futuro."
    )


def render_metrics_table(result: BacktestResult) -> None:
    """Mostra a tabela de erros do backtest, ordenada por MAE."""
    st.subheader("Tabela de erros")
    st.caption(
        "MAE e RMSE em pontos percentuais. O backtest é de um passo à frente, "
        "com janela expansiva e sem embaralhamento."
    )
    display = result.metrics.rename(
        columns={
            "model_label": "Modelo",
            "mae": "MAE (p.p.)",
            "rmse": "RMSE (p.p.)",
            "n": "Previsões",
        }
    )[["Modelo", "MAE (p.p.)", "RMSE (p.p.)", "Previsões"]]
    st.dataframe(
        display,
        hide_index=True,
        width="stretch",
        column_config={
            "MAE (p.p.)": st.column_config.NumberColumn(format="%.3f"),
            "RMSE (p.p.)": st.column_config.NumberColumn(format="%.3f"),
            "Previsões": st.column_config.NumberColumn(format="%d"),
        },
    )


def comparison_table(result: BacktestResult) -> pd.DataFrame:
    """Monta a tabela mensal de valores reais e previsões do backtest."""
    predictions = result.predictions
    observed = (
        predictions.drop_duplicates("date")
        .set_index("date")[["actual"]]
        .rename(columns={"actual": "IPCA observado (%)"})
    )
    forecasts = predictions.pivot(
        index="date", columns="model_label", values="forecast"
    )
    label_order = [
        predictions.loc[predictions["model"] == model_key, "model_label"].iloc[0]
        for model_key in MODEL_ORDER
        if (predictions["model"] == model_key).any()
    ]
    forecasts = forecasts.reindex(columns=label_order)
    table = observed.join(forecasts).sort_index()
    table.index = table.index.strftime("%m/%Y")
    table.index.name = "Mês"
    return table.reset_index()


def render_backtest(result: BacktestResult) -> None:
    """Renderiza comparação, tabela de erros e downloads do backtest."""
    st.divider()
    st.subheader("Backtest: previsões versus valores reais")
    st.caption(
        f"Treino inicial: {result.initial_train_size} meses, até "
        f"{month_label(result.initial_train_end)}. Teste: {result.test_size} meses, de "
        f"{month_label(result.test_start)} a {month_label(result.test_end)}. "
        "Cada previsão usa apenas os meses anteriores ao seu alvo."
    )
    st.plotly_chart(backtest_figure(result), width="stretch")

    render_metrics_table(result)
    with st.expander("Ver comparação mensal e baixar resultados"):
        st.dataframe(
            comparison_table(result),
            hide_index=True,
            width="stretch",
        )
        export = result.predictions.copy()
        export["date"] = export["date"].dt.strftime("%Y-%m")
        export["origin"] = export["origin"].dt.strftime("%Y-%m")
        export = export.rename(
            columns={
                "date": "mes_alvo",
                "origin": "origem",
                "model": "modelo",
                "model_label": "nome_modelo",
                "forecast": "previsao",
                "actual": "observado",
                "error": "erro",
                "abs_error": "erro_absoluto",
                "history_size": "meses_treino",
            }
        )
        st.download_button(
            "Baixar previsões do backtest (CSV)",
            data=_csv_bytes(export),
            file_name="macromind_backtest.csv",
            mime="text/csv",
            key="download_backtest",
        )


def render_data_section(
    series: pd.Series, source: str, refreshed_at: datetime | None
) -> None:
    """Renderiza detalhes de procedência e download da série usada."""
    with st.expander("Dados e reprodutibilidade"):
        st.markdown(
            f"- **Fonte:** {source}\n"
            f"- **Endpoint do BCB:** {SGS_IPCA_URL}\n"
            f"- **Atualização local:** {utc_label(refreshed_at)}\n"
            f"- **Período analisado:** {month_label(series.index[0])} a "
            f"{month_label(series.index[-1])} ({len(series)} observações)\n"
            "- **Unidade:** variação mensal do IPCA em percentual."
        )
        st.caption(
            "Os testes automatizados usam séries sintéticas. Nenhuma observação "
            "econômica é criada ou imputada pela aplicação."
        )
        export = pd.DataFrame(
            {
                "data": series.index.strftime("%Y-%m-%d"),
                "ipca": series.to_numpy(),
            }
        )
        st.download_button(
            "Baixar série usada (CSV)",
            data=_csv_bytes(export),
            file_name="macromind_ipca.csv",
            mime="text/csv",
            key="download_series",
        )


def render_analysis(
    analysis: dict[str, Any],
    source: str,
    refreshed_at: datetime | None,
) -> None:
    """Renderiza os resultados completos de uma análise já executada."""
    render_forecasts(analysis["backtest"], analysis["forecast"])
    render_backtest(analysis["backtest"])
    render_data_section(analysis["series"], source, refreshed_at)
    generated_at = analysis.get("generated_at")
    if generated_at is not None:
        st.caption(
            f"Análise executada localmente em {generated_at.strftime('%d/%m/%Y %H:%M')}."
        )


def load_data_or_stop() -> Any:
    """Carrega os dados e encerra a página com instruções se nada existir."""
    try:
        with st.spinner("Carregando a série do IPCA..."):
            return load_ipca_data(db_path=DB_PATH)
    except DataUnavailableError as exc:
        st.error("Não foi possível carregar a série do IPCA.")
        st.markdown(
            "A API do Banco Central não respondeu e não há dados no cache local. "
            "Importe um CSV com a série mensal do IPCA para continuar. "
            "Nenhuma previsão será exibida sem dados reais."
        )
        st.info(str(exc))
        with st.expander("Importar CSV", expanded=True):
            render_csv_importer(st, "offline")
        st.stop()
    except DataError as exc:
        st.error(f"Erro ao carregar os dados: {exc}")
        st.stop()


def main() -> None:
    """Ponto de entrada do dashboard."""
    st.set_page_config(
        page_title="MacroMind | IPCA",
        page_icon="📈",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    st.markdown(
        """
        <style>
          .block-container {padding-top: 2.2rem; padding-bottom: 3rem; max-width: 1180px;}
          [data-testid="stSidebar"] {background-color: var(--secondary-background-color);}
          [data-testid="stMetric"] {
              background: var(--secondary-background-color);
              border: 1px solid rgba(128, 128, 128, 0.18);
              border-radius: 0.8rem;
              padding: 0.9rem 1rem;
          }
          .mm-kicker {color: #2563eb; font-size: 0.75rem; font-weight: 700;
                      letter-spacing: 0.11em; text-transform: uppercase;}
        </style>
        """,
        unsafe_allow_html=True,
    )

    st.markdown(
        '<div class="mm-kicker">Data Science · Inflação brasileira</div>',
        unsafe_allow_html=True,
    )
    st.title("MacroMind")
    area = st.sidebar.radio(
        "Área", ["Pesquisa reproduzível", "MVP original (experimental)"]
    )
    if area == "Pesquisa reproduzível":
        from src.research_dashboard import render

        render()
        return
    st.warning(
        "MVP retrospectivo experimental: a versão atual da série não contém vintages nem "
        "datas históricas de divulgação. A origem indica o último mês observado, não a "
        "data em que o dado foi publicado. CSV importado tem procedência não verificada."
    )
    st.markdown(
        "Previsão da inflação mensal (IPCA) com **modelo ingênuo, Ridge e ARIMA**, "
        "validação temporal e backtesting de um passo à frente."
    )

    data_result = load_data_or_stop()
    show_flash_messages()
    if data_result.warning:
        st.warning(data_result.warning)

    data = data_result.data
    source = data_result.source
    refreshed_at = data_result.refreshed_at
    if data.empty:
        st.error("O armazenamento local não contém observações.")
        st.stop()

    min_date = pd.Timestamp(data["date"].min()).to_period("M").to_timestamp()
    max_date = pd.Timestamp(data["date"].max()).to_period("M").to_timestamp()
    default_start = max(min_date, max_date - pd.DateOffset(months=119))
    data_fingerprint = f"{min_date:%Y%m}_{max_date:%Y%m}_{len(data)}"

    with st.sidebar:
        st.header("Dados")
        st.caption(f"**Fonte:** {source}")
        st.caption(
            f"**Última observação:** {month_label(max_date)}  \n"
            f"**Atualização local:** {utc_label(refreshed_at)}"
        )
        if st.button(
            "Atualizar pela API do BCB",
            width="stretch",
            help="Faz uma nova consulta à API SGS 433 e substitui o cache local.",
        ):
            try:
                with st.spinner("Consultando a API do Banco Central..."):
                    updated = load_ipca_data(db_path=DB_PATH, force_refresh=True)
            except DataUnavailableError as exc:
                st.session_state["data_error"] = str(exc)
            else:
                st.session_state.pop("analysis", None)
                if updated.warning:
                    st.session_state["data_warning"] = updated.warning
                else:
                    st.session_state["data_notice"] = (
                        f"Dados atualizados pela API até {month_label(updated.data['date'].max())}."
                    )
            st.rerun()

        with st.expander("Importar série por CSV"):
            render_csv_importer(st, "sidebar")

        st.divider()
        st.header("Análise")
        start_date = st.date_input(
            "Data inicial",
            value=default_start.date(),
            min_value=min_date.date(),
            max_value=max_date.date(),
            format="DD/MM/YYYY",
            key=f"start_{data_fingerprint}",
        )
        end_date = st.date_input(
            "Data final",
            value=max_date.date(),
            min_value=min_date.date(),
            max_value=max_date.date(),
            format="DD/MM/YYYY",
            key=f"end_{data_fingerprint}",
        )

        range_is_valid = start_date <= end_date
        selected = pd.Series(dtype=float)
        test_months: int | None = None
        run_clicked = False

        if not range_is_valid:
            st.error("A data inicial deve ser anterior ou igual à data final.")
        else:
            start_month = pd.Timestamp(start_date).to_period("M").to_timestamp()
            end_month = pd.Timestamp(end_date).to_period("M").to_timestamp()
            range_mask = (data["date"] >= start_month) & (data["date"] <= end_month)
            try:
                selected = ensure_monthly_series(
                    pd.Series(
                        data.loc[range_mask, "ipca"].to_numpy(),
                        index=pd.DatetimeIndex(data.loc[range_mask, "date"]),
                        name="ipca",
                    )
                )
            except SeriesValidationError as exc:
                st.error(f"Intervalo inválido: {exc}")
                selected = pd.Series(dtype=float)

            if len(selected) < MIN_ANALYSIS_OBSERVATIONS:
                st.warning(
                    f"O intervalo selecionado tem {len(selected)} meses. "
                    f"Escolha pelo menos {MIN_ANALYSIS_OBSERVATIONS} para treino e teste."
                )
            else:
                max_test = min(
                    MAX_TEST_MONTHS, len(selected) - DEFAULT_MIN_TRAIN_OBSERVATIONS
                )
                default_test = min(DEFAULT_TEST_MONTHS, max_test)
                test_months = int(
                    st.number_input(
                        "Meses de teste no backtest",
                        min_value=MIN_TEST_MONTHS,
                        max_value=int(max_test),
                        value=int(default_test),
                        step=1,
                        help=(
                            "Os últimos meses formam o teste. O treino se expande "
                            "a cada origem e nunca inclui o mês que está sendo previsto."
                        ),
                        key=f"test_{data_fingerprint}_{start_month:%Y%m}_{end_month:%Y%m}",
                    )
                )
                st.caption("Horizonte: 1 mês à frente.")
                run_clicked = st.button(
                    "Executar análise",
                    type="primary",
                    width="stretch",
                )

    if not range_is_valid:
        st.warning("Corrija o intervalo de datas na barra lateral para continuar.")
        st.stop()
    if selected.empty:
        st.warning("Não há observações no intervalo selecionado.")
        st.stop()

    last_value = float(selected.iloc[-1])
    metrics_columns = st.columns(4)
    metrics_columns[0].metric(
        "Último IPCA no intervalo",
        f"{last_value:.2f}%",
        help=f"Observado em {month_label(selected.index[-1])}.",
    )
    metrics_columns[1].metric("Observações", f"{len(selected)}")
    metrics_columns[2].metric("Horizonte", "1 mês")
    metrics_columns[3].metric("Modelos", "3", help="Ingênuo, Ridge e ARIMA.")

    st.divider()
    st.subheader("Histórico da inflação")
    st.caption(
        f"{month_label(selected.index[0])} a {month_label(selected.index[-1])} · "
        f"{len(selected)} observações · série ordenada cronologicamente."
    )
    st.plotly_chart(history_figure(selected), width="stretch")

    if len(selected) < MIN_ANALYSIS_OBSERVATIONS:
        st.info(
            f"Selecione ao menos {MIN_ANALYSIS_OBSERVATIONS} meses para executar "
            "o backtest e gerar previsões."
        )
        st.stop()

    if test_months is None:
        st.info("Ajuste o intervalo e o tamanho do teste na barra lateral.")
        st.stop()

    signature = _series_signature(selected, test_months, source)
    analysis_failed = False
    if run_clicked:
        st.session_state.pop("analysis", None)
        with st.spinner("Treinando modelos e executando o backtest..."):
            try:
                models = create_models()
                backtest = run_backtest(
                    selected,
                    models=models,
                    test_size=test_months,
                    min_train_observations=DEFAULT_MIN_TRAIN_OBSERVATIONS,
                )
                forecast = forecast_next_month(selected, models)
            except (BacktestError, SeriesValidationError, ValueError) as exc:
                analysis_failed = True
                st.error(f"Não foi possível executar a análise: {exc}")
            else:
                st.session_state["analysis"] = {
                    "signature": signature,
                    "backtest": backtest,
                    "forecast": forecast,
                    "series": selected,
                    "generated_at": datetime.now(),
                }

    analysis = st.session_state.get("analysis")
    if analysis is not None and analysis["signature"] == signature:
        render_analysis(analysis, source, refreshed_at)
    elif analysis is not None:
        st.info(
            "Os parâmetros de análise mudaram. Clique em **Executar análise** "
            "para gerar resultados com a seleção atual."
        )
    elif not analysis_failed:
        st.info(
            "Escolha o intervalo e o tamanho do teste na barra lateral e clique em "
            "**Executar análise**."
        )
        st.markdown(
            "O treino é sempre anterior ao teste. A cada mês avaliado, os modelos "
            "são reajustados apenas com meses anteriores ao alvo. A disponibilidade "
            "histórica das versões atuais não é verificada neste painel experimental."
        )


if __name__ == "__main__":
    main()
