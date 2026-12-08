from streamlit.testing.v1 import AppTest

def test_radar_render(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "history").write_text("existing file")
    app = AppTest.from_string("""
import numpy as np
import pandas as pd
from modules import technical_signal_view as radar
c=np.arange(100.,400.)
bars=pd.DataFrame(dict(Open=c,High=c+1,Low=c-1,Close=c,Volume=1000.),index=pd.bdate_range("2024-01-01",periods=len(c)))
radar.load_bars=lambda ticker: bars
radar.render_technical_radar(pd.DataFrame({"Yahoo_Ticker":["AAA","BBB","CCC","DDD"]}))
""", default_timeout=60).run()
    assert not app.exception
    assert not app.warning
    rendered = "\n".join(element.value for element in app.markdown)
    assert all(ticker in rendered for ticker in ("AAA", "BBB", "CCC", "DDD"))
    assert "radar-card" in rendered
    assert "Signalets detaljer" not in rendered
    assert "Rekonstrueret signalhistorik" not in rendered
    assert not (tmp_path / ".technical_radar_history" / "technical_signals.json").exists()
