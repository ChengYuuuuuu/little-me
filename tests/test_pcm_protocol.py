import struct

from sensors.pcm_protocol import AUDIO, Packet, PacketParser, encode_packet

def test_fragmented_packet_and_resynchronisation():
    packet = Packet(AUDIO, 7, 3, 320, 12345, 3, 0, struct.pack("<hhh", 1, -2, 3))
    wire = b"boot log\n" + encode_packet(packet)
    parser = PacketParser(); found = []
    for byte in wire: found.extend(parser.feed(bytes([byte])))
    assert found == [packet]
    assert parser.discarded_bytes == len(b"boot log\n")

def test_crc_corruption_is_rejected_then_next_packet_recovered():
    first = bytearray(encode_packet(Packet(AUDIO, 1, 0, 0, 1, 1, 0, b"\0\0")))
    first[-1] ^= 0xFF
    second = Packet(AUDIO, 1, 1, 1, 2, 1, 0, b"\1\0")
    parser = PacketParser()
    assert parser.feed(bytes(first) + encode_packet(second)) == [second]
    assert parser.corrupt_packets == 1
