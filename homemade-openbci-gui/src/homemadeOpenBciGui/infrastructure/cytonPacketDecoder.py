"""Decode and assemble the binary stream emitted by Cyton boards."""

from dataclasses import dataclass

import numpy as np

from homemadeOpenBciGui.domain.errors import ValidationError


PACKET_SIZE = 33
START_BYTE = 0xA0
ADC_TO_MICROVOLTS = 4.5 / 24.0 / ((1 << 23) - 1) * 1_000_000.0


def decodeSigned24(data: bytes) -> int:
    if len(data) != 3:
        raise ValidationError("A signed 24-bit value requires three bytes")
    value = int.from_bytes(data, "big")
    return value - (1 << 24) if value & (1 << 23) else value


@dataclass(frozen=True)
class CytonPacket:
    packetNumber: int
    channelValues: np.ndarray


def decodeCytonPacket(packet: bytes) -> CytonPacket:
    if len(packet) != PACKET_SIZE:
        raise ValidationError("A Cyton packet must contain 33 bytes")
    if packet[0] != START_BYTE or packet[-1] & 0xF0 != 0xC0:
        raise ValidationError("Invalid Cyton packet boundary")
    counts = [decodeSigned24(packet[2 + index * 3 : 5 + index * 3]) for index in range(8)]
    return CytonPacket(
        packetNumber=packet[1],
        channelValues=np.asarray(counts, dtype=np.float64) * ADC_TO_MICROVOLTS,
    )


class CytonStreamDecoder:
    """Incremental decoder that resynchronizes after noise or partial reads."""

    def __init__(self) -> None:
        self._buffer = bytearray()
        self.invalidPacketCount = 0

    def feed(self, data: bytes) -> list[CytonPacket]:
        self._buffer.extend(data)
        packets = []
        while len(self._buffer) >= PACKET_SIZE:
            try:
                startIndex = self._buffer.index(START_BYTE)
            except ValueError:
                self.invalidPacketCount += len(self._buffer)
                self._buffer.clear()
                break
            if startIndex:
                del self._buffer[:startIndex]
                self.invalidPacketCount += startIndex
            if len(self._buffer) < PACKET_SIZE:
                break
            candidate = bytes(self._buffer[:PACKET_SIZE])
            if candidate[-1] & 0xF0 != 0xC0:
                del self._buffer[0]
                self.invalidPacketCount += 1
                continue
            packets.append(decodeCytonPacket(candidate))
            del self._buffer[:PACKET_SIZE]
        return packets
