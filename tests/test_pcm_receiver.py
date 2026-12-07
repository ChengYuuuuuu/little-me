import json
from pathlib import Path

from sensors.pcm_protocol import AUDIO, START, STOP, METADATA, STATUS_PAYLOAD, Packet
from sensors.pcm_receiver import RecordingSession

def test_streams_wav_and_marks_sequence_gap_invalid(tmp_path: Path):
    rec = RecordingSession(tmp_path/"x.wav", tmp_path/"x.json", "x", "b", "d", 0.00025)
    rec.start(Packet(START, 1, 0, 0, 10, 0, 0, METADATA.pack(16000,16,1,16384,100,90,80,0)))
    rec.audio(Packet(AUDIO, 1, 1, 0, 20, 2, 0, b"\1\0\2\0"))
    rec.audio(Packet(AUDIO, 1, 3, 3, 30, 1, 0, b"\3\0"))
    info = rec.finish(Packet(STOP,1,4,4,40,0,1,STATUS_PAYLOAD.pack(4,3,1,1,0,90,80,70)))
    assert info["received_sample_count"] == 3
    assert info["missing_sample_count"] == 1
    assert info["packet_loss"] == 1
    assert not info["valid"]
    assert (tmp_path/"x.wav").stat().st_size == 44 + 6
    assert json.loads((tmp_path/"x.json").read_text())["validity_status"] == "invalid_data_loss"
