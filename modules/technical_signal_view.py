import pandas as pd
from pathlib import Path
from modules.technical_signal_history import record_observations
import streamlit as st
import yfinance as yf
from modules.technical_signal_engine import analyze

@st.cache_data(ttl=900, show_spinner=False)
def load_bars(ticker):
    # Conservative: exclude today's exchange-local bar even after close.
    stock = yf.Ticker(ticker)
    bars = stock.history(period="2y",interval="1d",auto_adjust=True)
    if bars.empty or bars.index.tz is None:
        return pd.DataFrame()
    today = pd.Timestamp.now(tz=bars.index.tz).date()
    # Include today's bar only when Yahoo reports the regular session ended.
    try:
        meta = stock.history_metadata
        end = pd.to_datetime(meta["currentTradingPeriod"]["regular"]["end"], unit="s", utc=True)
        session_date = end.tz_convert(bars.index.tz).date()
        closed = session_date == today and pd.Timestamp.now(tz="UTC") >= end + pd.Timedelta(minutes=20)
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        closed = False
    bars = bars[bars.index.date <= today] if closed else bars[bars.index.date < today]
    if bars.empty or (today-bars.index[-1].date()).days>5:
        return pd.DataFrame()
    return bars

def select_tickers(watchlist):
    if watchlist is None or watchlist.empty:
        return [], []
    col = next((c for c in ("Yahoo_Ticker","Ticker") if c in watchlist),None)
    if col is None:
        return [], ["Watchlist mangler Yahoo_Ticker eller Ticker."]
    raw = [str(x).strip().upper() for x in watchlist[col].dropna() if str(x).strip()]
    unique = list(dict.fromkeys(raw))
    notes = []
    if len(raw)!=len(unique):
        notes.append("Dubletter ignoreres.")
    if len(unique)!=5:
        notes.append("Angiv fem unikke tickere i Excel Watchlist. Kun de første fem analyseres.")
    return unique[:5],notes

def render_technical_radar(watchlist):
    st.subheader("Teknisk Signal Radar")
    st.caption(
        "Kompakt overblik over tekniske anbefalinger og prisniveauer · "
        "justerede dagskurser · ingen handelsordrer"
    )
    tickers, notes = select_tickers(watchlist)
    for note in notes:
        st.warning(note)
    if not tickers:
        st.info("Tilføj tickere i Watchlist-arket i AI_portfolio.xlsx.")
        return

    with st.expander("Tekniske signalvægte"):
        from modules.technical_signal_engine import WEIGHTS

        weights = {
            key: st.number_input(
                key, min_value=0, max_value=100, value=value,
                key="radar_weight_" + key,
            )
            for key, value in WEIGHTS.items()
        }
        st.caption("Vægtene normaliseres automatisk og gælder denne session.")
    if not sum(weights.values()):
        st.warning("Mindst én signalvægt skal være positiv.")
        return

    results = {}
    for ticker in tickers:
        try:
            results[ticker] = analyze(load_bars(ticker), weights)
        except Exception:
            results[ticker] = dict(
                status="BLOCKED", score=None, formation="—",
                reason="Data kunne ikke hentes eller beregnes",
            )

    recommendations = {
        "READY": "Købskandidat",
        "WATCH": "Afvent bekræftelse",
        "MONITOR": "Overvåg",
        "NO SIGNAL": "Intet købssignal",
        "BLOCKED": "Data utilstrækkelige",
    }
    status_labels = {
        "READY": "🟢 READY",
        "WATCH": "🟠 WATCH",
        "MONITOR": "⚪ MONITOR",
        "NO SIGNAL": "⚪ NO SIGNAL",
        "BLOCKED": "🔴 BLOCKED",
    }

    def price_text(value):
        if value is None or pd.isna(value):
            return "—"
        return f"{float(value):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")

    rows = []
    ranked = sorted(
        results,
        key=lambda ticker: (
            results[ticker]["score"]
            if results[ticker]["score"] is not None
            else -1
        ),
        reverse=True,
    )
    for ticker in ranked:
        item = results[ticker]
        data = item.get("data")
        latest = data.iloc[-1] if data is not None and not data.empty else None
        previous = data.iloc[-21:-1] if data is not None and len(data) > 1 else pd.DataFrame()
        support = float(previous["Low"].min()) if not previous.empty else None
        resistance = float(previous["High"].max()) if not previous.empty else None
        close = float(latest["Close"]) if latest is not None else None
        atr = float(latest["ATR"]) if latest is not None and pd.notna(latest["ATR"]) else None
        level = item.get("level")

        if item["status"] == "READY":
            entry = close
        elif level is not None:
            entry = float(level)
        elif not previous.empty:
            # Conditional breakout trigger: prior 20-session closing high.
            entry = float(previous["Close"].max())
        else:
            entry = None
        target = entry + 2 * atr if entry is not None and atr is not None else None

        rows.append({
            "Aktie": ticker,
            "Anbefaling": recommendations.get(item["status"], item["status"]),
            "Signaltype": item.get("formation", "—"),
            "Styrke / 100": round(float(item["score"]), 1) if item["score"] is not None else "—",
            "Kurs": price_text(close),
            "Entry": price_text(entry),
            "Target": price_text(target),
            "Modstand": price_text(resistance),
            "Støtte": price_text(support),
            "Status": status_labels.get(item["status"], item["status"]),
            "Dato": item.get("date", "—"),
        })

    counts = {status: sum(item["status"] == status for item in results.values()) for status in recommendations}
    metrics = st.columns(4)
    metrics[0].metric("Købskandidater", counts["READY"])
    metrics[1].metric("Afvent bekræftelse", counts["WATCH"])
    metrics[2].metric("Overvåg", counts["MONITOR"])
    metrics[3].metric("Ingen data", counts["BLOCKED"])

    st.dataframe(
        pd.DataFrame(rows),
        hide_index=True,
        use_container_width=True,
    )
    st.caption(
        "Entry for READY er seneste afsluttede kurs; ved WATCH eller en "
        "registreret formation er det formationens niveau. Uden aktiv "
        "formation vises foregående 20 handelsdages højeste lukkekurs som "
        "mulig breakout-trigger. Target er et teknisk estimat på +2 ATR fra "
        "entry. Ved Afvent/Intet købssignal er entry og target betingede "
        "referencepunkter, ikke et købssignal. Støtte og modstand viser "
        "laveste/højeste observerede niveau i de foregående 20 handelsdage."
    )

    try:
        observations = record_observations(
            Path(".technical_radar_history/technical_signals.json"),
            results,
            weights,
        )
    except (OSError, ValueError) as exc:
        st.warning(f"Signalhistorik kunne ikke gemmes: {exc}")
    else:
        with st.expander("Observeret signalhistorik (lokal)"):
            observed = pd.DataFrame(observations)
            st.dataframe(observed, hide_index=True, use_container_width=True)
            st.download_button(
                "Eksportér observeret historik",
                observed.to_csv(index=False),
                file_name="technical_observations.csv",
                mime="text/csv",
            )

    ticker = st.selectbox("Vælg aktie for signalets detaljer", tickers, key="technical_radar_ticker")
    item = results[ticker]
    if "data" not in item:
        st.warning(item["reason"])
        return

    with st.expander("Signalets detaljer"):
        st.write(item["formation"], "·", item["reason"])
        if item.get("level") is not None:
            st.write("Formationens bekræftelsesniveau:", price_text(item["level"]))
        st.markdown("**Signalets komponenter**")
        for name, value in item["factors"].items():
            left, right = st.columns([1, 3])
            left.write(name)
            right.progress(float(value) / 100, text=f"{value:.0f}/100")

    with st.expander("Rekonstrueret signalhistorik"):
        history = []
        previous_state = None
        data = item["data"]
        for end in range(max(253, len(data) - 59), len(data) + 1):
            historical_item = analyze(data.iloc[:end], weights)
            state = (historical_item["status"], historical_item["formation"])
            if state != previous_state:
                history.append({
                    key: historical_item.get(key)
                    for key in ("date", "price", "status", "formation", "score")
                })
                previous_state = state
        st.caption("Rekonstrueret historik for de seneste 60 handelsdage.")
        history_df = pd.DataFrame(history)
        st.dataframe(history_df, hide_index=True, use_container_width=True)
        st.download_button(
            "Download signalhistorik (CSV)",
            history_df.to_csv(index=False),
            file_name=f"technical_{ticker}.csv",
            mime="text/csv",
        )
