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
    if len(unique)!=4:
        notes.append("Angiv fire unikke tickere i Excel Watchlist. Kun de første fire analyseres.")
    return unique[:4],notes

def render_technical_radar(watchlist):
    st.subheader("Teknisk Signal Radar")
    st.caption(
        "Tekniske signaler pr. aktie · justerede dagskurser · "
        "prisniveauer er referencepunkter, ikke handelsordrer"
    )
    tickers, notes = select_tickers(watchlist)
    for note in notes:
        st.warning(note)
    if not tickers:
        st.info("Tilføj fire tickere i Watchlist-arket i AI_portfolio.xlsx.")
        return
    if len(tickers) != 4:
        st.info("Dashboardet vises, når Watchlist indeholder fire unikke tickere.")
        return

    with st.expander("Tekniske signalvægte"):
        from modules.technical_signal_engine import WEIGHTS

        weights = {
            name: st.number_input(
                name,
                min_value=0,
                max_value=100,
                value=value,
                key="radar_weight_" + name,
            )
            for name, value in WEIGHTS.items()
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
                status="BLOCKED",
                score=None,
                formation="—",
                reason="Data kunne ikke hentes eller beregnes",
            )

    names = {
        "ENR.DE": "Siemens Energy",
        "ENR.XETRA": "Siemens Energy",
        "NKT.CO": "NKT",
        "UNH": "UnitedHealth Group",
        "IVN.TO": "Ivanhoe Mines",
        "VWS.CO": "Vestas Wind Systems",
        "MSF.DE": "Microsoft",
    }
    venues = {
        ".DE": ("XETRA", "EUR"),
        ".CO": ("Copenhagen", "DKK"),
        ".TO": ("Toronto", "CAD"),
        ".L": ("London", "GBP"),
        ".AX": ("ASX", "AUD"),
    }
    currency_symbols = {
        "EUR": "€",
        "DKK": "kr.",
        "USD": "$",
        "CAD": "C$",
        "GBP": "£",
        "AUD": "A$",
    }
    recommendation = {
        "READY": ("KØBSKANDIDAT", "🟢"),
        "WATCH": ("OVERVÅG", "🟠"),
        "MONITOR": ("AFVENT", "⚪"),
        "NO SIGNAL": ("AFVENT", "⚪"),
        "BLOCKED": ("DATAFEJL", "🔴"),
    }
    formation_names = {
        "Double Bottom": "Dobbeltbund",
        "Breakout": "Brud",
        "Trend Pullback": "Tilbagetrækning i optrend",
        "Trend Reversal": "Trendvending",
        "Momentum Continuation": "Fortsættende momentum",
        "Ingen": "Ingen tydelig formation",
    }
    phase_names = {
        "EARLY_REVERSAL": "Tidligt vendingssignal",
        "POSITIVE_MOMENTUM": "Positivt momentum bekræftet",
        "CONFIRMED_PATTERN": "Formation bekræftet",
        "WAITING": "Afventer teknisk bekræftelse",
        "UNAVAILABLE": "Datagrundlag utilstrækkeligt",
    }

    def identity(ticker):
        normalized = ticker.upper()
        venue, currency = "—", "USD"
        for suffix, values in venues.items():
            if normalized.endswith(suffix):
                venue, currency = values
                break
        if normalized in {"ENR.DE", "ENR.XETRA"}:
            venue, currency = "XETRA", "EUR"
        elif normalized == "UNH":
            venue, currency = "NYSE", "USD"
        elif normalized in {"ABB", "ASML"}:
            venue, currency = "NYSE/NASDAQ", "USD"
        return names.get(normalized, normalized), venue, currency

    def price_text(value, currency):
        if value is None or pd.isna(value):
            return "—"
        number = f"{float(value):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        symbol = currency_symbols.get(currency, currency)
        return f"{number} {symbol}"

    ranked = sorted(
        results,
        key=lambda ticker: (
            results[ticker]["score"]
            if results[ticker]["score"] is not None
            else -1
        ),
        reverse=True,
    )

    observations = []
    for index in range(0, len(ranked), 2):
        columns = st.columns(2)
        for slot, ticker in enumerate(ranked[index:index + 2]):
            with columns[slot]:
                item = results[ticker]
                data = item.get("data")
                latest = data.iloc[-1] if data is not None and not data.empty else None
                previous = data.iloc[-21:-1] if data is not None and len(data) > 1 else pd.DataFrame()
                support = float(previous["Low"].min()) if not previous.empty else None
                resistance = float(previous["High"].max()) if not previous.empty else None
                close = float(latest["Close"]) if latest is not None else None
                atr = (
                    float(latest["ATR"])
                    if latest is not None and pd.notna(latest["ATR"])
                    else None
                )
                level = item.get("level")
                if item["status"] == "READY":
                    entry = close
                    entry_note = "Seneste afsluttede kurs"
                elif level is not None:
                    entry = float(level)
                    entry_note = "Formationens niveau"
                elif not previous.empty:
                    entry = float(previous["Close"].max())
                    entry_note = "Ved bekræftet udbrud"
                else:
                    entry = None
                    entry_note = "Ikke tilgængelig"

                stop_loss = entry - atr if entry is not None and atr is not None else None
                target = entry + 3 * atr if entry is not None and atr is not None else None
                upside = (
                    (target / entry - 1) * 100
                    if target is not None and entry is not None and entry > 0
                    else None
                )
                status_text, status_icon = recommendation.get(
                    item["status"], (item["status"], "⚪")
                )
                company, venue, currency = identity(ticker)
                signal_type = formation_names.get(
                    item.get("formation", "—"), item.get("formation", "—")
                )
                score = item.get("score")

                with st.container(border=True):
                    heading = st.columns([5, 1])
                    heading[0].markdown(f"## {company}")
                    heading[0].caption(f"{ticker} · {venue} · {currency}")
                    heading[1].markdown(f"**{status_icon} {status_text}**")
                    st.divider()

                    signal_columns = st.columns(2)
                    signal_columns[0].caption("Signaltype")
                    signal_columns[0].markdown(f"### {signal_type}")
                    signal_columns[0].caption(item.get("reason", ""))
                    phase = item.get("phase", "WAITING")
                    if phase == "EARLY_REVERSAL":
                        st.warning("Tidlig vending · RSI/dobbeltbund er et observationssignal, ikke et købssignal.")
                    elif phase == "POSITIVE_MOMENTUM":
                        st.success("Positivt momentum bekræftet · optrend, positivt 1W/1M-momentum og kurs over MA20.")
                    elif phase == "CONFIRMED_PATTERN":
                        st.info("Formation bekræftet · kontrollér fortsat trend og signalstyrke.")
                    else:
                        st.caption(phase_names.get(phase, phase_names["WAITING"]))
                    signal_columns[1].caption("Signalstyrke")
                    signal_columns[1].markdown(
                        f"## {float(score):.0f} / 100" if score is not None else "## —"
                    )
                    if score is not None:
                        signal_columns[1].progress(
                            min(1.0, max(0.0, float(score) / 100)),
                        )
                    st.divider()

                    row = st.columns(2)
                    row[0].metric("Entry-kurs", price_text(entry, currency))
                    row[1].metric("Target-kurs", price_text(target, currency))
                    row[0].caption(entry_note)
                    row[1].caption("Teoretisk kursmål · 3 × ATR(14)")

                    row = st.columns(2)
                    row[0].metric("Modstand", price_text(resistance, currency))
                    row[1].metric("Støtte", price_text(support, currency))

                    row = st.columns(2)
                    row[0].metric(
                        "Afkastpotentiale fra entry",
                        f"{upside:+.1f} %" if upside is not None else "—",
                    )
                    row[1].metric("Stop-loss – eksempel", price_text(stop_loss, currency))
                    if target is not None and stop_loss is not None:
                        st.caption(
                            "Referenceberegning: stop-loss 1 × ATR under entry og "
                            "target 3 × ATR over entry · Risk/Reward 1:3,0. "
                            "Ved AFVENT/OVERVÅG er entry et betinget niveau, ikke et købssignal."
                        )
                    else:
                        st.caption("Prisniveauer beregnes ikke, når datagrundlaget er utilstrækkeligt.")

                    with st.expander("Signalets detaljer"):
                        st.write(item.get("reason", ""))
                        if level is not None:
                            st.write("Formationens niveau:", price_text(level, currency))
                        if item.get("factors"):
                            st.markdown("**Signalets komponenter**")
                            for name, value in item["factors"].items():
                                left, right = st.columns([1, 3])
                                left.write(name)
                                right.progress(
                                    min(1.0, max(0.0, float(value) / 100)),
                                    text=f"{value:.0f}/100",
                                )

                    if data is not None and not data.empty:
                        history = []
                        previous_state = None
                        for end in range(max(253, len(data) - 59), len(data) + 1):
                            historical_item = analyze(data.iloc[:end], weights)
                            state = (
                                historical_item["status"],
                                historical_item["formation"],
                                historical_item.get("phase"),
                            )
                            if state != previous_state:
                                history.append({
                                    key: historical_item.get(key)
                                    for key in ("date", "price", "status", "formation", "phase", "score")
                                })
                                previous_state = state
                        with st.expander("Rekonstrueret signalhistorik"):
                            st.caption("Rekonstrueret historik for de seneste 60 handelsdage.")
                            history_df = pd.DataFrame(history)
                            st.dataframe(
                                history_df,
                                hide_index=True,
                                use_container_width=True,
                            )
                            st.download_button(
                                "Download signalhistorik (CSV)",
                                history_df.to_csv(index=False),
                                file_name=f"technical_{ticker}.csv",
                                mime="text/csv",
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
