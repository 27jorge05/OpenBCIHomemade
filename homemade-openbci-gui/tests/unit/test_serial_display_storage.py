import json
import struct
import tempfile
import unittest
from pathlib import Path

import numpy as np

from homemadeOpenBciGui.domain.channelProcessor import ChannelConfiguration
from homemadeOpenBciGui.domain.dataSource import BoardType, SourceConfiguration
from homemadeOpenBciGui.domain.session import RecordingSession
from homemadeOpenBciGui.domain.signalBlock import ProcessedSignalBlock, RawSignalBlock
from homemadeOpenBciGui.infrastructure.cytonPacketDecoder import ADC_TO_MICROVOLTS, CytonStreamDecoder
from homemadeOpenBciGui.infrastructure.numpySessionStorage import NumpySessionStorage
from homemadeOpenBciGui.infrastructure.serialDataSource import SerialDataSource
from homemadeOpenBciGui.infrastructure.virtualCytonDataSource import VirtualCytonDataSource
from homemadeOpenBciGui.presentation.signalDisplayModel import DisplayMode, SignalDisplayModel, SignalMode


def signed24(value: int) -> bytes:
    return (value if value >= 0 else value + (1 << 24)).to_bytes(3, "big")


def packet(number: int, offset: int = 0) -> bytes:
    channels = b"".join(signed24(offset + index + 1) for index in range(8))
    return bytes((0xA0, number & 0xFF)) + channels + struct.pack(">hhh", 0, 0, 1000) + bytes((0xC0,))


class FakeSerialTransport:
    def __init__(self, payload: bytes, chunkSize: int = 17) -> None:
        self.payload = bytearray(payload)
        self.chunkSize = chunkSize
        self.writes = []
        self.closed = False

    def read(self, size: int) -> bytes:
        count = min(size, self.chunkSize, len(self.payload))
        data = bytes(self.payload[:count])
        del self.payload[:count]
        return data

    def write(self, data: bytes) -> int:
        self.writes.append(data)
        return len(data)

    def close(self) -> None:
        self.closed = True


def rawBlock(channelCount: int = 8, sampleRate: float = 250.0, sampleCount: int = 100) -> RawSignalBlock:
    timeValues = np.arange(sampleCount) / sampleRate
    values = np.vstack([np.sin(2 * np.pi * (index + 1) * timeValues) for index in range(channelCount)])
    return RawSignalBlock(values, sampleRate, 0, 0.0, tuple(f"CH{index + 1}" for index in range(channelCount)), np.zeros(sampleCount, dtype=np.bool_))


class SerialDisplayStorageTests(unittest.TestCase):
    def testStreamDecoderResynchronizesPartialPackets(self) -> None:
        decoder = CytonStreamDecoder()
        self.assertEqual(decoder.feed(b"noise" + packet(1)[:10]), [])
        packets = decoder.feed(packet(1)[10:] + packet(2))
        self.assertEqual([item.packetNumber for item in packets], [1, 2])
        self.assertGreaterEqual(decoder.invalidPacketCount, 5)

    def testSerialCytonReadsBlockAndDetectsLoss(self) -> None:
        transport = FakeSerialTransport(packet(10) + packet(12))
        source = SerialDataSource(SourceConfiguration(BoardType.CYTON, "/dev/fake", 2), transport)
        source.connect()
        source.start()
        block = source.readBlock()
        source.stop()
        self.assertEqual(block.values.shape, (8, 2))
        self.assertAlmostEqual(block.values[0, 0], ADC_TO_MICROVOLTS)
        self.assertEqual(block.missingSamples.tolist(), [False, True])
        self.assertEqual(transport.writes, [b"b", b"s"])

    def testSerialDaisyAssemblesBothBanks(self) -> None:
        transport = FakeSerialTransport(packet(1, 0) + packet(2, 100))
        source = SerialDataSource(SourceConfiguration(BoardType.CYTON_DAISY, "/dev/fake", 1), transport)
        source.start()
        block = source.readBlock()
        self.assertEqual(block.values.shape, (16, 1))
        self.assertAlmostEqual(block.values[8, 0], 101 * ADC_TO_MICROVOLTS)
        self.assertFalse(block.missingSamples[0])

    def testDisplaySupportsTimeFftBandsAndRollingWindow(self) -> None:
        raw = rawBlock(sampleCount=500)
        processed = ProcessedSignalBlock(raw.values * 0.5, 0, (1,) * 8)
        model = SignalDisplayModel(8, 250.0, 1.0)
        model.append(raw, processed)
        timeSeries = model.series(0, DisplayMode.TIME_SERIES, SignalMode.BOTH)
        spectrum = model.series(0, DisplayMode.FFT, SignalMode.PROCESSED)
        bands = model.series(0, DisplayMode.BAND_POWER, SignalMode.RAW)
        self.assertEqual(timeSeries.xValues.size, 250)
        self.assertIsNotNone(timeSeries.rawValues)
        self.assertIsNotNone(timeSeries.processedValues)
        self.assertEqual(spectrum.xValues.size, 126)
        self.assertEqual(bands.rawValues.size, 5)

    def testSessionStorageWritesSeparatedDataAndMetadata(self) -> None:
        raw = rawBlock(sampleCount=20)
        processed = ProcessedSignalBlock(raw.values * 0.5, 0, (1,) * 8)
        session = RecordingSession("session-test", (ChannelConfiguration("CH1", ()),))
        session.addRawBlock(raw)
        session.addProcessedBlock(processed)
        session.finish()
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "recording"
            NumpySessionStorage().save(session, destination)
            with np.load(destination.with_suffix(".npz")) as data:
                np.testing.assert_array_equal(data["rawValues"], raw.values)
                np.testing.assert_array_equal(data["processedValues"], processed.values)
            metadata = json.loads(destination.with_suffix(".json").read_text(encoding="utf-8"))
            self.assertEqual(metadata["sampleCount"], 20)
            self.assertEqual(metadata["channelCount"], 8)
            with self.assertRaisesRegex(Exception, "already exists"):
                NumpySessionStorage().save(session, destination)

    def testSiblingSimulatorProvidesEightRealSerialChannels(self) -> None:
        source = VirtualCytonDataSource(SourceConfiguration(BoardType.CYTON, "automatic", 10))
        source.connect()
        source.start()
        try:
            block = source.readBlock()
        finally:
            source.stop()
            source.disconnect()
        self.assertEqual(block.values.shape, (8, 10))
        self.assertEqual(block.sampleRate, 250.0)
        self.assertEqual(int(block.missingSamples.sum()), 0)


if __name__ == "__main__":
    unittest.main()
