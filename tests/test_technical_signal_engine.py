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
