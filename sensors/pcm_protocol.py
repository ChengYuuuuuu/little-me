"""Binary wire protocol shared by the ESP32 PCM receiver and tests."""
from __future__ import annotations

from dataclasses import dataclass
import struct
import zlib

MAGIC = b"DBPC"
VERSION = 1
START, AUDIO, STOP, STATUS, DIAGNOSTIC = 1, 2, 3, 4, 5
HEADER = struct.Struct("<4sBBHIIQQHHI")
CRC = struct.Struct("<I")
METADATA = struct.Struct("<IHHIIIIB3x")
STATUS_PAYLOAD = struct.Struct("<QQQIIIII")
MAX_PAYLOAD = 64 * 1024

@dataclass(frozen=True)
class Packet:
    packet_type: int
    session_id: int
    sequence: int
    first_sample: int
    uptime_us: int
    sample_count: int
    flags: int
    payload: bytes

def encode_packet(packet: Packet) -> bytes:
    header = HEADER.pack(MAGIC, VERSION, packet.packet_type, HEADER.size,
        packet.session_id, packet.sequence, packet.first_sample, packet.uptime_us,
        packet.sample_count, packet.flags, len(packet.payload))
    return header + packet.payload + CRC.pack(zlib.crc32(header + packet.payload) & 0xFFFFFFFF)

class PacketParser:
    """Incremental parser that resynchronises after logs, corruption, and partial reads."""
    def __init__(self):
        self.buffer = bytearray()
        self.corrupt_packets = 0
        self.discarded_bytes = 0

    def feed(self, data: bytes) -> list[Packet]:
        self.buffer.extend(data)
        packets: list[Packet] = []
        while True:
            marker = self.buffer.find(MAGIC)
            if marker < 0:
                keep = min(len(self.buffer), len(MAGIC) - 1)
                self.discarded_bytes += len(self.buffer) - keep
                if keep:
                    del self.buffer[:-keep]
                else:
                    self.buffer.clear()
                break
            if marker:
                self.discarded_bytes += marker
                del self.buffer[:marker]
            if len(self.buffer) < HEADER.size:
                break
            fields = HEADER.unpack_from(self.buffer)
            _, version, kind, header_len, session, sequence, first, uptime, count, flags, length = fields
            if version != VERSION or header_len != HEADER.size or length > MAX_PAYLOAD:
                self.corrupt_packets += 1
                del self.buffer[0]
                continue
            total = HEADER.size + length + CRC.size
            if len(self.buffer) < total:
                break
            expected = CRC.unpack_from(self.buffer, HEADER.size + length)[0]
            actual = zlib.crc32(self.buffer[:HEADER.size + length]) & 0xFFFFFFFF
            if actual != expected:
                self.corrupt_packets += 1
                del self.buffer[0]
                continue
            payload = bytes(self.buffer[HEADER.size:HEADER.size + length])
            packets.append(Packet(kind, session, sequence, first, uptime, count, flags, payload))
            del self.buffer[:total]
        return packets

def unpack_metadata(payload: bytes) -> dict:
    values = METADATA.unpack(payload)
    keys = ("sample_rate", "bits_per_sample", "channels", "ring_buffer_bytes",
            "free_heap", "minimum_free_heap", "largest_free_block", "selected_input_channel")
    return dict(zip(keys, values))

def unpack_status(payload: bytes) -> dict:
    values = STATUS_PAYLOAD.unpack(payload)
    keys = ("captured_samples", "transmitted_samples", "dropped_samples", "overflow_count",
            "transmission_errors", "free_heap", "minimum_free_heap", "largest_free_block")
    return dict(zip(keys, values))
