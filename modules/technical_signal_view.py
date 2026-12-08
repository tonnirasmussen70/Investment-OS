import pandas as pd
from html import escape as escape_html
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
        "Justerede dagskurser · prisniveauer er referencepunkter, ikke handelsordrer"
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

    st.markdown(
        """
        <style>
        .radar-card {
            box-sizing: border-box;
            background: #25272b;
            border: 1px solid #303238;
            border-radius: 12px;
            padding: 12px;
            margin: 0 0 10px 0;
            color: #f5f6f7;
        }
        .radar-card-header {
            display: flex;
            justify-content: space-between;
            align-items: flex-start;
            gap: 8px;
            border-bottom: 1px solid #41434a;
            padding-bottom: 8px;
            margin-bottom: 8px;
        }
        .radar-company { font-size: 19px; line-height: 1.15; font-weight: 700; }
        .radar-ticker { color: #aeb4bf; font-size: 11px; margin-top: 3px; }
        .radar-status {
            white-space: nowrap;
            border-radius: 12px;
            background: #38312d;
            color: #ff6d00;
            padding: 3px 8px;
            font-size: 10px;
            font-weight: 700;
        }
        .radar-top {
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 8px;
            border-bottom: 1px solid #41434a;
            padding: 2px 0 9px;
            margin-bottom: 9px;
        }
        .radar-label { color: #aeb4bf; font-size: 11px; }
        .radar-signal { color: #f5f6f7; font-size: 17px; font-weight: 700; margin-top: 3px; }
        .radar-score { font-size: 19px; font-weight: 700; margin: 2px 0 4px; }
        .radar-track { height: 6px; background: #3a3c42; border-radius: 5px; overflow: hidden; }
        .radar-fill { height: 100%; border-radius: 5px; }
        .radar-metrics { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
        .radar-metric {
            min-height: 68px;
            box-sizing: border-box;
            background: #202226;
            border-radius: 10px;
            padding: 8px 9px;
        }
        .radar-value { font-size: 21px; line-height: 1.15; font-weight: 700; margin-top: 6px; }
        .radar-hint { color: #aeb4bf; font-size: 10px; margin-top: 4px; }
        .radar-action {
            border-top: 1px solid #41434a;
            margin-top: 9px;
            padding-top: 7px;
            color: #e8e9eb;
            font-size: 11px;
            line-height: 1.3;
        }
        .radar-action strong { color: #aeb4bf; font-size: 10px; }
        @media (max-width: 700px) {
            .radar-company { font-size: 16px; }
            .radar-value { font-size: 18px; }
            .radar-metric { min-height: 62px; }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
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
                status_text, _ = recommendation.get(
                    item["status"], (item["status"], "⚪")
                )
                company, venue, currency = identity(ticker)
                signal_type = formation_names.get(
                    item.get("formation", "—"), item.get("formation", "—")
                )
                score = item.get("score")
                phase = item.get("phase", "WAITING")
                score_color = (
                    "#00c853" if item["status"] == "READY"
                    else "#ff6d00" if item["status"] == "WATCH"
                    else "#f44336" if item["status"] == "BLOCKED"
                    else "#d7d9de"
                )
                score_value = (
                    f"{float(score):.0f} / 100" if score is not None else "—"
                )
                score_fill = (
                    min(100, max(0, float(score))) if score is not None else 0
                )
                if item["status"] == "READY":
                    action_text = "Setup bekræftet. Kontrollér entry og stop før en eventuel handel."
                elif item["status"] == "WATCH" and phase == "EARLY_REVERSAL":
                    action_text = "Afvent dagslukning og volumen. Overvej først entry ved bekræftet brud."
                elif item["status"] == "WATCH":
                    action_text = "Afvent teknisk bekræftelse før en eventuel entry."
                elif item["status"] == "BLOCKED":
                    action_text = "Ingen vurdering: kontrollér datagrundlaget."
                else:
                    action_text = "Afvent nyt signal, og følg støtte og modstand."

                def metric_box(label, value, color, hint=""):
                    return (
                        '<div class="radar-metric">'
                        f'<div class="radar-label">{escape_html(label)}</div>'
                        f'<div class="radar-value" style="color:{color}">{escape_html(value)}</div>'
                        f'<div class="radar-hint">{escape_html(hint)}</div>'
                        "</div>"
                    )

                card_html = (
                    '<div class="radar-card">'
                    '<div class="radar-card-header"><div>'
                    f'<div class="radar-company">{escape_html(company)}</div>'
                    f'<div class="radar-ticker">{escape_html(ticker)} · {escape_html(venue)} · {escape_html(currency)}</div>'
                    '</div>'
                    f'<span class="radar-status">{escape_html(status_text)}</span></div>'
                    '<div class="radar-top">'
                    '<div><div class="radar-label">Signaltype</div>'
                    f'<div class="radar-signal">{escape_html(signal_type)}</div>'
                    f'<div class="radar-hint">{escape_html(phase_names.get(phase, phase_names["WAITING"]))}</div></div>'
                    '<div><div class="radar-label">Signalstyrke</div>'
                    f'<div class="radar-score" style="color:{score_color}">{escape_html(score_value)}</div>'
                    '<div class="radar-track"><div class="radar-fill" '
                    f'style="width:{score_fill}%;background:{score_color}"></div></div></div>'
                    '</div><div class="radar-metrics">'
                    + metric_box("Entry-kurs", price_text(entry, currency), "#f5f6f7", entry_note)
                    + metric_box("Target-kurs", price_text(target, currency), "#00c853", "Teoretisk kursmål · 3 × ATR")
                    + metric_box("Modstand", price_text(resistance, currency), "#ff6d00")
                    + metric_box("Støtte", price_text(support, currency), "#f5f6f7")
                    + metric_box("Afkastpotentiale fra entry", f"{upside:+.1f} %" if upside is not None else "—", "#00c853")
                    + metric_box("Stop-loss – eksempel", price_text(stop_loss, currency), "#f44336", "Risk/Reward 1:3")
                    + '</div><div class="radar-action"><strong>Anbefalet handling</strong><br>'
                    + escape_html(action_text)
                    + '</div></div>'
                )
                st.markdown(card_html, unsafe_allow_html=True)
