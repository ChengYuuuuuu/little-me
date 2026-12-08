from fastapi.testclient import TestClient
import state_engine.api as api_module
from state_engine.api import app
from state_engine.pet import PetState

client=TestClient(app)
def test_versioned_replay_api_and_device_route():
    assert client.get("/api/v1/health").status_code==200
    state=client.get("/api/v1/replay/state",params={"index":0,"model":"C"}).json()
    assert state["schema_version"]=="1.0" and "structure" in state
    assert client.get("/device").status_code==200
    assert client.get("/studio").status_code==200
    assert client.get("/sprites/terrian_base.png").status_code==200

def test_latest_frame_is_bounded_single_value():
    for i in range(3): assert client.post(f"/api/v1/frame?sequence={i}",content=b"jpeg",headers={"content-type":"image/jpeg"}).status_code==200
    meta=client.get("/api/v1/frame/meta").json(); assert meta["sequence"]==2 and meta["encoded_size"]==4
    latest=client.get("/api/v1/frame/latest"); assert latest.headers["etag"]=='"2"'
    assert client.get("/api/v1/frame/latest",headers={"If-None-Match":'"2"'}).status_code==304

def test_current_activity_and_device_metrics_endpoints():
    ignored={"predicted_class":"Typing","confidence":.8,"timestamp_utc":"2031-01-01T00:00:00Z"}
    assert client.post("/api/v1/activity/current",json=ignored).json()["status"]=="ignored"
    activity={"predicted_class":"Laughter","confidence":.8,"timestamp_utc":"2031-01-01T00:00:20Z"}
    assert client.post("/api/v1/activity/current",json=activity).status_code==200
    assert client.get("/api/v1/activity/current").json()["predicted_class"]=="Laughter"
    metrics={"frame_id":3,"download_ms":12.5,"decode_ms":30,"display_ms":31,"display_fps":8.2,"free_heap":100000,"free_psram":0,"download_failures":0,"dropped_frames":0}
    assert client.post("/api/v1/frame/device-metrics",json=metrics).status_code==200

def test_simulation_is_explicitly_synthetic():
    r=client.post("/api/v1/simulate",json={"features":{"A01":1},"missing":True}).json()
    assert r["activity"]["mode"]=="synthetic" and r["mode"]=="replay"

def test_evolution_studio_is_isolated_from_replay():
    before=client.get("/api/v1/evolution/replay",params={"index":6}).json()
    studio=client.post("/api/v1/evolution/simulate",json={"day":7,"scores":{"temperature":100,"rainfall":0}}).json()
    after=client.get("/api/v1/evolution/replay",params={"index":6}).json()
    assert studio["mode"]=="studio" and before==after

def test_live_update_is_persistent_and_idempotent_by_date(tmp_path,monkeypatch):
    monkeypatch.setattr(api_module,"pet",PetState(tmp_path/"pet.json"))
    features={k:.5 for k in ["G02","G03","G05","G06","G07","A01","A02","A03","A04","A05","A06","A09"]}
    body={"timestamp_utc":"2031-01-01T23:00:00Z","features":features,"quality":{k:1 for k in features}}
    a=client.post("/api/v1/state/update",json=body).json(); b=client.post("/api/v1/state/update",json=body).json()
    assert a["growth"]["maturity"]==b["growth"]["maturity"]
    assert client.get("/api/v1/state/current").json()["mode"]=="live"
