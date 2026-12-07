from fastapi.testclient import TestClient
from state_engine.api import app

client=TestClient(app)
def test_versioned_replay_api_and_device_route():
    assert client.get("/api/v1/health").status_code==200
    state=client.get("/api/v1/replay/state",params={"index":0,"model":"C"}).json()
    assert state["schema_version"]=="1.0" and "structure" in state
    assert client.get("/device").status_code==200
    assert client.get("/studio").status_code==200
    assert client.get("/legacy-tree").status_code==200
    assert client.get("/legacy-pond-3d").status_code==200
    assert client.get("/models/README.md").status_code==200
    assert client.get("/sprites/terrian_base.png").status_code==200

def test_latest_frame_is_bounded_single_value():
    for i in range(3): assert client.post(f"/api/v1/frame?sequence={i}",content=b"jpeg",headers={"content-type":"image/jpeg"}).status_code==200
    meta=client.get("/api/v1/frame/meta").json(); assert meta["sequence"]==2 and meta["encoded_size"]==4

def test_simulation_is_explicitly_synthetic():
    r=client.post("/api/v1/simulate",json={"features":{"A01":1},"missing":True}).json()
    assert r["activity"]["mode"]=="synthetic" and r["mode"]=="replay"

def test_live_update_is_persistent_and_idempotent_by_date():
    features={k:.5 for k in ["G02","G03","G05","G06","G07","A01","A02","A03","A04","A05","A06","A09"]}
    body={"timestamp_utc":"2031-01-01T23:00:00Z","features":features,"quality":{k:1 for k in features}}
    a=client.post("/api/v1/state/update",json=body).json(); b=client.post("/api/v1/state/update",json=body).json()
    assert a["growth"]["maturity"]==b["growth"]["maturity"]
    assert client.get("/api/v1/state/current").json()["mode"]=="live"
