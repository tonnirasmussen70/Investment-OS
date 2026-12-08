"""Experimental daily technical radar; no order or portfolio mutations."""
import numpy as np
import pandas as pd

WEIGHTS = dict(RSI=20, MACD=20, Trend=20, Pattern=15, Volume=15, Momentum=10)


def wilder(series, n=14):
    out = pd.Series(np.nan, index=series.index)
    valid = series.dropna()
    if len(valid) >= n:
        seed = valid.iloc[:n].mean()
        tail = pd.concat([pd.Series([seed], index=valid.index[n-1:n]), valid.iloc[n:]])
        out.loc[tail.index] = tail.ewm(alpha=1/n, adjust=False).mean()
    return out


def indicators(bars):
    d = bars.sort_index().copy()
    c = d.Close
    delta = c.diff()
    gain, loss = wilder(delta.clip(lower=0)), wilder(-delta.clip(upper=0))
    d["RSI"] = (100-100/(1+gain/loss)).mask((gain==0)&(loss==0),50)
    d["MACD"] = c.ewm(span=12,adjust=False).mean()-c.ewm(span=26,adjust=False).mean()
    d["Signal"] = d.MACD.ewm(span=9,adjust=False).mean()
    d["Histogram"] = d.MACD-d.Signal
    for n in (20,50):
        d[f"MA{n}"] = c.rolling(n).mean()
    tr = pd.concat([d.High-d.Low,(d.High-c.shift()).abs(),(d.Low-c.shift()).abs()],axis=1).max(axis=1)
    d["ATR"] = wilder(tr)
    d["RVOL"] = d.Volume/d.Volume.shift().rolling(20).mean()
    for name,n in zip(("1W","1M","3M","6M","12M"),(5,21,63,126,252)):
        d[name] = c.pct_change(n,fill_method=None)
    d["Acceleration"] = .5*d["1W"]+.3*d["1M"]-.15*d["3M"]-.05*d["6M"]
    return d


def _blocked(reason):
    return dict(
        status="BLOCKED",
        score=None,
        formation="—",
        phase="UNAVAILABLE",
        reason=reason,
    )


def _clean_ohlcv(bars):
    """Filter bad historical OHLCV rows, but never signal from a stale last bar."""
    required = ["Open", "High", "Low", "Close", "Volume"]
    missing = [column for column in required if column not in bars.columns]
    if missing:
        return None, 0, f"Yahoo-data mangler OHLCV-felter: {', '.join(missing)}."

    data = bars.copy()
    for column in required:
        data[column] = pd.to_numeric(data[column], errors="coerce")

    duplicate_count = int(data.index.duplicated(keep="last").sum())
    if duplicate_count:
        data = data.loc[~data.index.duplicated(keep="last")]
    data = data.sort_index()

    prices = data[["Open", "High", "Low", "Close"]]
    finite = np.isfinite(data[required].to_numpy(dtype=float)).all(axis=1)
    positive_prices = (prices > 0).all(axis=1).to_numpy()
    nonnegative_volume = (data["Volume"] >= 0).to_numpy()
    valid_high = (
        data["High"] >= data[["Open", "Close", "Low"]].max(axis=1)
    ).to_numpy()
    valid_low = (
        data["Low"] <= data[["Open", "Close", "High"]].min(axis=1)
    ).to_numpy()
    valid = finite & positive_prices & nonnegative_volume & valid_high & valid_low

    if len(data) and not valid[-1]:
        problems = []
        if not finite[-1]:
            problems.append("manglende eller ikke-numeriske OHLCV-værdier")
        if not positive_prices[-1]:
            problems.append("ikke-positive kursværdier")
        if not nonnegative_volume[-1]:
            problems.append("negativ volumen")
        if not valid_high[-1] or not valid_low[-1]:
            problems.append("uoverensstemmende OHLC-kurser")
        latest = data.index[-1]
        date = latest.date().isoformat() if hasattr(latest, "date") else str(latest)
        return (
            None,
            duplicate_count + 1,
            f"Seneste dagsbar ({date}) er ugyldig: {', '.join(problems)}.",
        )

    invalid_count = int((~valid).sum())
    data = data.loc[valid]
    discarded_count = duplicate_count + invalid_count
    return data, discarded_count, None


def analyze(bars, weights=None):
    if bars is None or not isinstance(bars, pd.DataFrame):
        return _blocked("Yahoo Finance returnerede ikke et OHLCV-datasæt.")
    if bars.empty:
        return _blocked("Yahoo Finance returnerede ingen dagsbarer.")

    data, discarded_count, error = _clean_ohlcv(bars)
    if error:
        return _blocked(error)
    if data is None:
        return _blocked("OHLCV-data kunne ikke klargøres.")
    if len(data) < 253:
        detail = (
            f" {discarded_count} ugyldige eller dublerede barer blev fjernet."
            if discarded_count
            else ""
        )
        return _blocked(
            f"Kun {len(data)} gyldige dagsbarer efter datarensning; mindst "
            f"253 kræves.{detail}"
        )

    d = indicators(data)
    x,p = d.iloc[-1],d.iloc[-2]
    indicator_fields = [
        "RSI", "MACD", "Signal", "MA20", "MA50", "ATR", "RVOL",
        "1W", "1M", "3M", "6M", "12M", "Acceleration",
    ]
    if not np.isfinite(x[indicator_fields].astype(float)).all():
        return _blocked(
            "Indikatorerne kunne ikke beregnes ud fra de seneste gyldige dagsbarer."
        )

    c = d.Close
    cross = x.MACD>x.Signal and p.MACD<=p.Signal
    rising = x.MA50>d.MA50.iloc[-6]
    up = x.MA20>x.MA50 and rising
    resistance = c.iloc[-21:-1].max()
    formation, confirmed, level = "Ingen",False,None
    # Only use pivots confirmed by two subsequent completed bars.
    lows = [i for i in range(max(2,len(d)-65),len(d)-2) if c.iloc[i]==c.iloc[i-2:i+3].min()]
    if len(lows)>=2:
        a,b = lows[-2:]
        if b-a>=5 and abs(c.iloc[a]/c.iloc[b]-1)<=.03:
            neck = c.iloc[a:b+1].max()
            if neck>max(c.iloc[a],c.iloc[b])*1.03 and x.Close>=c.iloc[b]:
                formation,confirmed,level="Double Bottom",bool(x.Close>neck),float(neck)
    if formation=="Ingen" and x.Close>resistance:
        formation,confirmed,level="Breakout",bool(x.RVOL>=1.5),float(resistance)
    if formation=="Ingen" and up and d.Low.iloc[-5:].min()<=x.MA20*1.02 and x.Close>p.Close:
        formation,confirmed,level="Trend Pullback",bool(x.Close>x.MA20 and x.MACD>x.Signal),float(x.MA20)
    if formation=="Ingen" and d.RSI.iloc[-15:].min()<30 and x.RSI>p.RSI:
        formation,confirmed,level="Trend Reversal",bool(x.RSI>50 and x.Close>x.MA20 and x.MACD>x.Signal),float(x.MA20)
    if formation=="Ingen" and up and x["1W"]>0 and x["1M"]>0:
        formation,confirmed,level="Momentum Continuation",bool(x.Acceleration>0 and x.Close>x.MA20 and x.MACD>x.Signal),float(x.MA20)
    factors = dict(RSI=100 if 50<=x.RSI<=70 else 60 if x.RSI>p.RSI else 20,
                   MACD=100 if cross else 80 if x.MACD>x.Signal else 50 if x.Histogram>p.Histogram else 0,
                   Trend=100 if up and x.Close>x.MA20 else 50 if x.Close>x.MA20 else 0,
                   Pattern=100 if confirmed else 60 if formation!="Ingen" else 0,
                   Volume=min(100,max(0,float(x.RVOL)*100/1.5)),
                   Momentum=100 if x["1W"]>0 and x["1M"]>0 and x.Acceleration>0 else 50 if x.Acceleration>0 else 0)
    w=WEIGHTS if weights is None else weights
    if set(w)!=set(WEIGHTS) or any(not np.isfinite(v) or v<0 for v in w.values()) or sum(w.values())<=0:
        raise ValueError("Invalid technical weights")
    score=sum(factors[k]*w[k] for k in w)/sum(w.values())
    status="READY" if score>=75 and confirmed else "WATCH" if score>=55 else "MONITOR" if score>=40 else "NO SIGNAL"
    early_reversal = formation in {"Double Bottom", "Trend Reversal"} and not confirmed
    positive_momentum = bool(
        up
        and x["1W"] > 0
        and x["1M"] > 0
        and x.Acceleration > 0
        and x.Close > x.MA20
        and x.MACD > x.Signal
    )
    phase = (
        "EARLY_REVERSAL" if early_reversal
        else "POSITIVE_MOMENTUM" if positive_momentum
        else "CONFIRMED_PATTERN" if confirmed
        else "WAITING"
    )
    reason = "Formation bekræftet" if confirmed else "Afventer teknisk bekræftelse"
    if discarded_count:
        reason += f" · {discarded_count} ugyldige eller dublerede dagsbarer filtreret"
    return dict(status=status,score=score,formation=formation,phase=phase,reason=reason,level=level,factors=factors,date=str(d.index[-1].date()),price=float(x.Close),data=d)
