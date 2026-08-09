"""Simulador local del protocolo serial OpenBCI Cyton."""

from .protocol import PACKET_SIZE, SAMPLE_RATE, buildPacket, decodePacket

__all__ = ["PACKET_SIZE", "SAMPLE_RATE", "buildPacket", "decodePacket"]
