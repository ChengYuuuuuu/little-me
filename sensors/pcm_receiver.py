"""Explicitly start an ESP32 PCM session and stream it directly to a WAV file."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import struct
import time
import uuid
import wave

from sensors.pcm_protocol import AUDIO, START, STATUS, STOP, PacketParser, unpack_metadata, unpack_status
from sensors.serial_receiver import choose_port

LOG = logging.getLogger("digital_bonsai.pcm")
ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA = ROOT / "data" / "acoustic"

def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

class RecordingSession:
    """Incremental WAV writer with integrity and validity tracking."""
    def __init__(self, wav_path: Path, metadata_path: Path, recording_id: str, batch_id: str,
                 device_id: str, expected_seconds: float | None = None):
        self.wav_path, self.metadata_path = wav_path, metadata_path
        self.recording_id, self.batch_id, self.device_id = recording_id, batch_id, device_id
        self.expected_seconds = expected_seconds
        self.wav = None
        self.info = {"recording_id": recording_id, "batch_id": batch_id, "device_id": device_id,
            "firmware_version": "pcm-protocol-v1", "start_utc": utc_now(), "end_utc": None,
            "device_start_uptime_us": None, "device_end_uptime_us": None,
            "expected_sample_count": None, "received_sample_count": 0, "missing_sample_count": 0,
            "packet_loss": 0, "corrupt_packets": 0, "buffer_overflow": 0,
            "recording_duration_seconds": 0.0, "valid": False, "validity_status": "recording"}
        self.next_sequence = self.next_sample = None

    def start(self, packet):
        config = unpack_metadata(packet.payload)
        if config["bits_per_sample"] != 16 or config["channels"] != 1:
            raise ValueError(f"unsupported PCM format: {config}")
        self.info.update(config)
        self.info["device_start_uptime_us"] = packet.uptime_us
        self.wav_path.parent.mkdir(parents=True, exist_ok=True)
        self.wav = wave.open(str(self.wav_path), "wb")
        self.wav.setnchannels(config["channels"])
        self.wav.setsampwidth(config["bits_per_sample"] // 8)
        self.wav.setframerate(config["sample_rate"])
        self.next_sequence = packet.sequence + 1
        self.next_sample = 0

    def audio(self, packet):
        if self.wav is None:
            raise ValueError("audio arrived before stream metadata")
        if packet.sequence != self.next_sequence:
            self.info["packet_loss"] += (packet.sequence - self.next_sequence) & 0xFFFFFFFF
        self.next_sequence = packet.sequence + 1
        if packet.first_sample != self.next_sample:
            if packet.first_sample > self.next_sample:
                self.info["missing_sample_count"] += packet.first_sample - self.next_sample
            else:
                self.info["validity_status"] = "overlap_or_reset"
        expected_bytes = packet.sample_count * 2
        if len(packet.payload) != expected_bytes:
            raise ValueError("audio payload length does not match sample count")
        # No interpolation: discontinuities remain documented in sidecar metadata.
        self.wav.writeframesraw(packet.payload)
        self.info["received_sample_count"] += packet.sample_count
        self.next_sample = packet.first_sample + packet.sample_count

    def finish(self, packet=None, parser=None, interrupted=False):
        if packet and packet.packet_type in (STOP, STATUS):
            self.info.update(unpack_status(packet.payload))
            self.info["device_end_uptime_us"] = packet.uptime_us
        if parser:
            self.info["corrupt_packets"] = parser.corrupt_packets
            self.info["discarded_stream_bytes"] = parser.discarded_bytes
        if self.wav:
            self.wav.close()
            self.wav = None
        rate = self.info.get("sample_rate", 0)
        received = self.info["received_sample_count"]
        self.info["recording_duration_seconds"] = received / rate if rate else 0.0
        if self.expected_seconds is not None and rate:
            self.info["expected_sample_count"] = round(self.expected_seconds * rate)
            self.info["duration_error_seconds"] = self.info["recording_duration_seconds"] - self.expected_seconds
        loss = self.info["missing_sample_count"] or self.info["packet_loss"] or self.info["corrupt_packets"]
        loss = loss or self.info.get("overflow_count", self.info["buffer_overflow"]) or interrupted
        self.info["valid"] = not bool(loss)
        self.info["validity_status"] = "valid" if self.info["valid"] else ("interrupted" if interrupted else "invalid_data_loss")
        self.info["end_utc"] = utc_now()
        self.info["recording_path"] = str(self.wav_path)
        self.metadata_path.parent.mkdir(parents=True, exist_ok=True)
        self.metadata_path.write_text(json.dumps(self.info, indent=2), encoding="utf-8")
        return self.info

def record(port=None, baud=115200, duration=None, batch_id="pilot", output_dir=DEFAULT_DATA,
           recording_id=None, device_id="esp32c6", stop_event=None):
    import serial
    output_dir = Path(output_dir)
    recording_id = recording_id or f"{batch_id}_{datetime.now().strftime('%Y%m%dT%H%M%S')}_{uuid.uuid4().hex[:6]}"
    session_id = uuid.uuid4().int & 0xFFFFFFFF or 1
    session = RecordingSession(output_dir / "recordings" / f"{recording_id}.wav",
        output_dir / "metadata" / f"{recording_id}.json", recording_id, batch_id, device_id, duration)
    parser = PacketParser()
    selected = choose_port(port)
    stopped = False
    with serial.Serial(selected, baud, timeout=0.2, write_timeout=1) as stream:
        stream.reset_input_buffer()
        stream.write(f"PCM_START {session_id}\n".encode("ascii")); stream.flush()
        deadline = time.monotonic() + 5
        started_at = None
        try:
            while True:
                chunk = stream.read(4096)
                for packet in parser.feed(chunk):
                    if packet.session_id != session_id:
                        continue
                    if packet.packet_type == START:
                        session.start(packet); started_at = time.monotonic()
                    elif packet.packet_type == AUDIO:
                        session.audio(packet)
                    elif packet.packet_type == STATUS:
                        session.info.update(unpack_status(packet.payload))
                    elif packet.packet_type == STOP:
                        stopped = True
                        return session.finish(packet, parser)
                if started_at is None and time.monotonic() > deadline:
                    raise TimeoutError("device did not acknowledge PCM_START")
                if started_at is not None and duration is not None and time.monotonic() - started_at >= duration:
                    stream.write(b"PCM_STOP\n"); stream.flush(); duration = None
                if started_at is not None and stop_event is not None and stop_event.is_set():
                    stream.write(b"PCM_STOP\n"); stream.flush(); stop_event = None; duration = None
        except (KeyboardInterrupt, serial.SerialException, OSError):
            if stream.is_open:
                try: stream.write(b"PCM_STOP\n"); stream.flush()
                except serial.SerialException: pass
            raise
        finally:
            if not stopped and session.wav:
                session.finish(parser=parser, interrupted=True)

def play(path: Path):
    import winsound
    winsound.PlaySound(str(Path(path).resolve()), winsound.SND_FILENAME)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--port"); p.add_argument("--baud", type=int, default=115200)
    p.add_argument("--duration", type=float, help="seconds; Ctrl+C also stops recording")
    p.add_argument("--batch", default="pilot"); p.add_argument("--output-dir", type=Path, default=DEFAULT_DATA)
    p.add_argument("--recording-id"); p.add_argument("--play", type=Path)
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if args.play: play(args.play); return
    info = record(args.port, args.baud, args.duration, args.batch, args.output_dir, args.recording_id)
    print(json.dumps(info, indent=2))

if __name__ == "__main__":
    main()
