from modules.technical_signal_history import record_observations

def test_observation_log(tmp_path):
    p=tmp_path/"history.json"
    r={"ABC":dict(date="2026-01-02",price=100.,status="WATCH",formation="Breakout",score=65.)}
    w={"RSI":20}
    assert len(record_observations(p,r,w))==1
    assert len(record_observations(p,r,w))==1
    r["ABC"].update(date="2026-01-05",status="READY",score=80.)
    assert len(record_observations(p,r,w))==2
    assert len(record_observations(p,r,w))==2
