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
    st.caption("Eksperimentel analyse • justerede dagskurser • dagens bar kræver verificeret sessionslukning • ingen handelsordrer")
    tickers,notes=select_tickers(watchlist)
    for note in notes:
        st.warning(note)
    if not tickers:
        st.info("Tilføj tickere i Watchlist-arket i AI_portfolio.xlsx.")
        return
    with st.expander("Tekniske signalvægte"):
        from modules.technical_signal_engine import WEIGHTS
        weights = {k: st.number_input(k, min_value=0, max_value=100, value=v, key="radar_weight_"+k) for k,v in WEIGHTS.items()}
        st.caption("Vægtene normaliseres automatisk og gælder denne session.")
    if not sum(weights.values()):
        st.warning("Mindst én signalvægt skal være positiv.")
        return
    results={}
    for ticker in tickers:
        try:
            results[ticker]=analyze(load_bars(ticker), weights)
        except Exception:
            results[ticker]=dict(status="BLOCKED",score=None,formation="—",reason="Data kunne ikke hentes eller beregnes")
    colors={"READY":"#16a34a","WATCH":"#d97706","MONITOR":"#64748b","NO SIGNAL":"#64748b","BLOCKED":"#dc2626"}
    labels={"READY":"🟢 READY","WATCH":"🟠 WATCH","MONITOR":"⚪ MONITOR","NO SIGNAL":"⚪ NO SIGNAL","BLOCKED":"🔴 BLOCKED"}
    ranked=sorted(results, key=lambda t: results[t]["score"] if results[t]["score"] is not None else -1, reverse=True)
    cols=st.columns(3)
    for col,status in zip(cols,("READY","WATCH","MONITOR")):
        col.metric(status,sum(r["status"]==status for r in results.values()))
    header=st.columns([1,2,2,1.5])
    for col,label in zip(header,("Aktie","Signaltype","Styrke / 100","Status")):
        col.markdown("**"+label+"**")
    for t in ranked:
        item=results[t]
        cols=st.columns([1,2,2,1.5])
        cols[0].write(t)
        cols[1].write(item["formation"])
        score=item["score"]
        if score is None:
            cols[2].write("—")
        else:
            cols[2].progress(float(score)/100,text=f"{score:.1f}")
        cols[3].write(labels.get(item["status"],item["status"]))
    st.divider()
    try:
        observations = record_observations(Path("history/technical_signals.json"), results, weights)
    except (OSError, ValueError) as exc:
        st.warning(f"Signalhistorik kunne ikke gemmes: {exc}")
    else:
        with st.expander("Observeret signalhistorik (lokal)"):
            observed = pd.DataFrame(observations)
            st.dataframe(observed, hide_index=True)
            st.download_button("Eksportér observeret historik", observed.to_csv(index=False), file_name="technical_observations.csv", mime="text/csv")
    ticker=st.selectbox("Vælg aktie",tickers,key="technical_radar_ticker")
    r=results[ticker]
    if "data" not in r:
        st.warning(r["reason"])
        return
    d=r["data"]
    st.write(r["formation"],r["reason"])
    if r["level"] is not None:
        st.write("Teknisk bekræftelsesniveau:",round(r["level"],2))
    st.markdown("**Signalets komponenter**")
    for name,value in r["factors"].items():
        left,right=st.columns([1,3])
        left.write(name)
        right.progress(float(value)/100,text=f"{value:.0f}/100")
    with st.expander("Tekniske grafer og nøgletal"):
        st.line_chart(d[["Close","MA20","MA50"]].tail(120))
        st.line_chart(d[["RSI"]].tail(120))
        st.line_chart(d[["MACD","Signal","Histogram"]].tail(120))
        st.bar_chart(d["Volume"].tail(120))
        st.dataframe(d[["1W","1M","3M","6M","12M","Acceleration","ATR","RVOL"]].tail(1))
    with st.expander("Rekonstrueret signalhistorik"):
        # Reconstruct recent historical changes without using future bars.
        history=[]
        previous=None
        for end in range(max(253,len(d)-59),len(d)+1):
            item=analyze(d.iloc[:end], weights)
            key=(item["status"],item["formation"])
            if key!=previous:
                history.append({k:item.get(k) for k in ("date","price","status","formation","score")})
                previous=key
        st.caption("Rekonstrueret signalhistorik, seneste 60 handelsdage (ikke permanent log).")
        history_df = pd.DataFrame(history)
        st.dataframe(history_df,hide_index=True,use_container_width=True)
        st.download_button("Download signalhistorik (CSV)", history_df.to_csv(index=False), file_name=f"technical_{ticker}.csv", mime="text/csv")
