"""Simulador local del protocolo serial OpenBCI Cyton."""

from .protocol import PACKET_SIZE, SAMPLE_RATE, build_packet, decode_packet

__all__ = ["PACKET_SIZE", "SAMPLE_RATE", "build_packet", "decode_packet"]
