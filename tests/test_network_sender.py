import socket
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pi.control import protocol
from pc.controller.network_sender import NetworkSender


def test_sender_assigns_incrementing_seq_and_sends_bytes():
    recv_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    recv_sock.bind(("127.0.0.1", 0))
    recv_sock.settimeout(1.0)
    port = recv_sock.getsockname()[1]

    sender = NetworkSender("127.0.0.1", port)
    try:
        sender.send(protocol.ControlPacket(seq=0, pan=0.5, tilt=-0.5))
        sender.send(protocol.ControlPacket(seq=0, pan=0.1, tilt=0.1))

        data1, _ = recv_sock.recvfrom(2048)
        data2, _ = recv_sock.recvfrom(2048)
        pkt1 = protocol.decode(data1)
        pkt2 = protocol.decode(data2)

        assert pkt1.seq == 1
        assert pkt2.seq == 2
        assert pkt1.pan == 0.5
    finally:
        sender.close()
        recv_sock.close()


def test_sender_clamps_out_of_range_values():
    recv_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    recv_sock.bind(("127.0.0.1", 0))
    recv_sock.settimeout(1.0)
    port = recv_sock.getsockname()[1]

    sender = NetworkSender("127.0.0.1", port)
    try:
        sender.send(protocol.ControlPacket(seq=0, pan=5.0, tilt=-5.0))
        data, _ = recv_sock.recvfrom(2048)
        pkt = protocol.decode(data)
        assert pkt.pan == 1.0
        assert pkt.tilt == -1.0
    finally:
        sender.close()
        recv_sock.close()
