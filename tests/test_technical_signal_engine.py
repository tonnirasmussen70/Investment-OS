import numpy as np
import pandas as pd
from modules.technical_signal_engine import analyze, indicators

def bars():
    c=np.arange(100.,400.)
    return pd.DataFrame(dict(Open=c,High=c+1,Low=c-1,Close=c,Volume=1000.),index=pd.bdate_range("2024-01-01",periods=len(c)))

def test_indicators():
    d=indicators(bars())
    assert d.RSI.iloc[-1]==100
    assert d.MA20.iloc[-1]==389.5
    assert d.MA50.iloc[-1]==374.5
    assert d.ATR.iloc[-1]==2
    assert d.RVOL.iloc[-1]==1
    assert np.isclose(d["1W"].iloc[-1],399/394-1)

def test_blocked():
    assert analyze(bars().head(100))["status"]=="BLOCKED"
    d=bars()
    d.iloc[-1,d.columns.get_loc("Close")]=np.nan
    assert analyze(d)["status"]=="BLOCKED"

def test_score_and_confirmation():
    r=analyze(bars())
    assert 0<=r["score"]<=100
    assert r["formation"]=="Breakout"
    assert r["status"]!="READY"

def test_no_future_indicator_dependency():
    d=bars()
    pd.testing.assert_frame_equal(indicators(d).iloc[:270],indicators(d.iloc[:270]))

def test_flat_rsi():
    d=bars()
    d[["Open","High","Low","Close"]]=100.
    assert indicators(d).RSI.iloc[-1]==50

def test_macd_reference():
    d=bars()
    fast=slow=100.
    signal=0.
    for price in d.Close.iloc[1:]:
        fast += 2/13*(price-fast)
        slow += 2/27*(price-slow)
        signal += 2/10*(fast-slow-signal)
    result=indicators(d).iloc[-1]
    assert np.isclose(result.MACD,fast-slow)
    assert np.isclose(result.Signal,signal)

def test_confirmed_breakout():
    d=bars()
    d.loc[d.index[-1],"Volume"]=2000.
    r=analyze(d)
    assert r["formation"]=="Breakout"
    assert r["factors"]["Pattern"]==100

def test_excel_selection():
    from modules.technical_signal_view import select_tickers
    d=pd.DataFrame({"Yahoo_Ticker":["ENR.DE","CLS","NKT.CO","ASML.AS","ABBN.SW"]})
    assert select_tickers(d)==(list(d.Yahoo_Ticker),[])
    d.loc[0,"Yahoo_Ticker"]="IVN.TO"
    assert select_tickers(d)[0][0]=="IVN.TO"
    d.loc[1,"Yahoo_Ticker"]="IVN.TO"
    assert len(select_tickers(d)[0])==4
    assert select_tickers(d)[1]

def test_invalid_ohlc():
    d=bars()
    d.loc[d.index[-1],"High"]=1.
    assert analyze(d)["status"]=="BLOCKED"

def test_custom_weights():
    from modules.technical_signal_engine import WEIGHTS
    w={k:0 for k in WEIGHTS}
    w["Trend"]=100
    r=analyze(bars(),w)
    assert r["score"]==r["factors"]["Trend"]
    assert r["status"]!="READY"

def test_double_bottom_confirmed():
    d=bars()
    c=np.r_[np.linspace(180,120,270),np.linspace(119,100,6),np.linspace(101,112,8),np.linspace(111,101,7),np.linspace(102,115,9)]
    d["Close"]=c
    d["Open"]=c
    d["High"]=c+1
    d["Low"]=c-1
    r=analyze(d)
    assert r["formation"]=="Double Bottom"
    assert r["factors"]["Pattern"]==100

def test_classification_prefix_is_reproducible():
    d=bars()
    a=analyze(d.iloc[:280])
    d.loc[d.index[280:],"Volume"]=999999
    b=analyze(d.iloc[:280])
    assert (a["score"],a["status"],a["formation"])==(b["score"],b["status"],b["formation"])

def with_close(c):
    d=bars()
    d["Close"]=c
    d["Open"]=c
    d["High"]=c+1
    d["Low"]=c-1
    return d

def test_trend_pullback():
    c=np.r_[np.linspace(100,400,295),390,385,380,381,390]
    r=analyze(with_close(c))
    assert r["formation"]=="Trend Pullback"

def test_momentum_continuation():
    c=np.r_[np.linspace(100,400,299),399]
    r=analyze(with_close(c))
    assert r["formation"]=="Momentum Continuation"

def test_trend_reversal():
    c=np.r_[np.linspace(400,100,295),101,102,103,104,105]
    r=analyze(with_close(c))
    assert r["formation"]=="Trend Reversal"
    assert r["status"]!="READY"
