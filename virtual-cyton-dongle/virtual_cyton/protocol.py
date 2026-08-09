"""Construccion y lectura de paquetes binarios Cyton de 33 bytes."""

from __future__ import annotations

import math
import struct

from .configuration import SignalParameters

SAMPLE_RATE = 250
CHANNELS = 8
DAISY_CHANNELS = 16
PACKET_SIZE = 33
START_BYTE = 0xA0
STOP_BYTE = 0xC0
SIGNAL_PROFILES = ("basic", "realistic")

_BASIC_FREQUENCIES = (
    10.0, 8.0, 12.0, 6.0, 18.0, 3.0, 22.0, 1.0,
    9.0, 11.0, 7.0, 14.0, 4.0, 16.0, 2.0, 20.0,
)

# Pesos espaciales aproximados. No representan un montaje clinico concreto,
# pero producen fuentes compartidas con distinta intensidad entre electrodos.
_ALPHA_WEIGHTS = (
    0.25, 0.30, 0.45, 0.55, 0.75, 1.00, 0.90, 0.70,
    0.20, 0.35, 0.50, 0.65, 0.85, 0.95, 0.80, 0.60,
)
_BLINK_WEIGHTS = (
    1.00, 0.90, 0.65, 0.35, 0.18, 0.08, 0.05, 0.04,
    0.95, 0.85, 0.55, 0.30, 0.15, 0.07, 0.04, 0.03,
)
_MUSCLE_WEIGHTS = (
    0.15, 0.35, 0.75, 1.00, 0.65, 0.30, 0.15, 0.10,
    0.20, 0.45, 0.85, 0.95, 0.55, 0.25, 0.12, 0.08,
)


def _signed24(value: int) -> bytes:
    value = max(-(1 << 23), min((1 << 23) - 1, value))
    if value < 0:
        value += 1 << 24
    return value.to_bytes(3, "big")


def _readSigned24(data: bytes) -> int:
    value = int.from_bytes(data, "big")
    return value - (1 << 24) if value & (1 << 23) else value


def _periodicGaussian(t: float, period: float, center: float, width: float) -> float:
    """Pulso gaussiano repetido, util para artefactos y actividad cardiaca."""
    phase = t % period
    distance = min(abs(phase - center), period - abs(phase - center))
    return math.exp(-0.5 * (distance / width) ** 2)


def _coloredNoise(t: float, channel: int) -> float:
    """Ruido determinista multibanda con mas energia en frecuencias bajas."""
    frequencies = (0.73, 1.37, 2.61, 4.93, 9.17, 17.3, 31.1, 43.7)
    noise = 0.0
    for index, frequency in enumerate(frequencies):
        phase = channel * 1.731 + index * 2.417
        amplitude = 105 / math.sqrt(frequency)
        noise += amplitude * math.sin(2 * math.pi * frequency * t + phase)
    return noise


def _basicChannel(t: float, channel: int, parameters: SignalParameters) -> float:
    frequency = _BASIC_FREQUENCIES[channel]
    alpha = 18_000 * math.sin(2 * math.pi * frequency * t + channel * 0.35)
    drift = 3_500 * math.sin(2 * math.pi * 0.25 * t + channel)
    mains = 800 * math.sin(2 * math.pi * parameters.mainsFrequency * t + channel * 0.1)
    return parameters.amplitudeScale * (alpha + drift + mains)


def _realisticChannel(t: float, channel: int, parameters: SignalParameters) -> float:
    """Mezcla EEG sintetica con fuentes cerebrales y artefactos periodicos."""
    phase = channel * 0.31

    # Fuentes compartidas: los canales quedan correlacionados, como ocurre al
    # observar las mismas fuentes de volumen desde electrodos diferentes.
    delta = 170 * math.sin(2 * math.pi * 2.1 * t + phase * 0.3)
    theta = 260 * math.sin(2 * math.pi * 6.2 * t + phase * 0.6)
    alphaEnvelope = 0.78 + 0.22 * math.sin(2 * math.pi * 0.11 * t)
    alpha = (
        900
        * _ALPHA_WEIGHTS[channel]
        * alphaEnvelope
        * math.sin(2 * math.pi * parameters.alphaFrequency * t + phase * 0.25)
    )
    beta = 150 * math.sin(2 * math.pi * 19.5 * t + phase * 1.2)
    local = 95 * math.sin(2 * math.pi * _BASIC_FREQUENCIES[channel] * t + phase)

    # Actividad no cerebral y condiciones instrumentales.
    drift = 115 * math.sin(2 * math.pi * 0.18 * t + phase)
    mains = 65 * math.sin(2 * math.pi * parameters.mainsFrequency * t + channel * 0.08)
    noise = parameters.noiseScale * _coloredNoise(t, channel)

    # Parpadeo amplio cada 8 s, principalmente visible en canales frontales.
    blink = 6_200 * _BLINK_WEIGHTS[channel] * _periodicGaussian(t, 8.0, 2.0, 0.16)
    blink -= 1_500 * _BLINK_WEIGHTS[channel] * _periodicGaussian(t, 8.0, 2.32, 0.22)

    # Rafaga EMG determinista: alta frecuencia con envolvente lenta.
    muscleEnvelope = _periodicGaussian(t, 13.0, 8.5, 0.70)
    muscleCarrier = (
        420 * math.sin(2 * math.pi * 32 * t + phase)
        + 330 * math.sin(2 * math.pi * 47 * t + phase * 1.7)
        + 210 * math.sin(2 * math.pi * 71 * t + phase * 0.8)
    )
    muscle = _MUSCLE_WEIGHTS[channel] * muscleEnvelope * muscleCarrier

    # Fuga cardiaca pequena, mas coherente entre canales.
    heartbeat = 190 * (0.35 + 0.65 * _BLINK_WEIGHTS[channel])
    heartbeat *= _periodicGaussian(t, 0.83, 0.08, 0.018)

    eeg = delta + theta + alpha + beta + local + drift + mains
    artifacts = blink + muscle + heartbeat
    return parameters.amplitudeScale * eeg + noise + parameters.artifactScale * artifacts


def syntheticChannels(
    sampleIndex: int,
    channelOffset: int = 0,
    profile: str = "realistic",
    parameters: SignalParameters | None = None,
) -> list[int]:
    """Genera ocho canales deterministas expresados en cuentas del ADC."""
    t = sampleIndex / SAMPLE_RATE
    if channelOffset not in (0, CHANNELS):
        raise ValueError("El banco debe comenzar en el canal 1 o en el canal 9")
    if profile not in SIGNAL_PROFILES:
        raise ValueError(f"Perfil desconocido: {profile}")
    activeParameters = parameters or SignalParameters()
    channels = []
    for channel in range(channelOffset, channelOffset + CHANNELS):
        value = (
            _basicChannel(t, channel, activeParameters)
            if profile == "basic"
            else _realisticChannel(t, channel, activeParameters)
        )
        channels.append(round(value))
    return channels


def buildDaisyPacket(
    packetIndex: int,
    profile: str = "realistic",
    parameters: SignalParameters | None = None,
) -> bytes:
    """Construye un paquete Daisy intercalando los bancos de 8 canales.

    Los contadores impares transportan CH1-CH8 y los pares CH9-CH16. Dos
    paquetes consecutivos forman una muestra de 16 canales a 125 Hz.
    """
    channelOffset = 0 if packetIndex & 1 else CHANNELS
    # Cada banco sale a 125 Hz. Duplicar el indice conserva en la señal
    # sintetica las frecuencias nominales calculadas sobre la base de 250 Hz.
    daisySampleIndex = ((packetIndex - 1) // 2) * 2
    return buildPacket(
        packetIndex,
        syntheticChannels(
            daisySampleIndex,
            channelOffset=channelOffset,
            profile=profile,
            parameters=parameters,
        ),
    )


def buildPacket(
    sampleIndex: int,
    channels: list[int] | None = None,
    profile: str = "realistic",
    parameters: SignalParameters | None = None,
) -> bytes:
    values = (
        syntheticChannels(sampleIndex, profile=profile, parameters=parameters)
        if channels is None
        else channels
    )
    if len(values) != CHANNELS:
        raise ValueError("Cyton requiere exactamente 8 canales")
    eeg = b"".join(_signed24(value) for value in values)
    accel = struct.pack(">hhh", 0, 0, 1000)
    return bytes((START_BYTE, sampleIndex & 0xFF)) + eeg + accel + bytes((STOP_BYTE,))


def decodePacket(packet: bytes) -> tuple[int, list[int], tuple[int, int, int]]:
    if len(packet) != PACKET_SIZE:
        raise ValueError("El paquete debe tener 33 bytes")
    if packet[0] != START_BYTE or packet[-1] & 0xF0 != 0xC0:
        raise ValueError("Cabecera o final de paquete invalido")
    channels = [_readSigned24(packet[2 + i * 3 : 5 + i * 3]) for i in range(CHANNELS)]
    accel = struct.unpack(">hhh", packet[26:32])
    return packet[1], channels, accel
