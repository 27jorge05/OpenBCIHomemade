import os
import threading
import time
import tty
import unittest
from unittest import mock
import ast
from pathlib import Path

from virtual_cyton.configuration import SignalParameters, SimulationConfiguration

from virtual_cyton.protocol import (
    PACKET_SIZE,
    buildDaisyPacket,
    buildPacket,
    decodePacket,
    syntheticChannels,
)
from virtual_cyton.simulator import VirtualCyton


class ProtocolTests(unittest.TestCase):
    def testPublicProductionNamesUseCamelCase(self):
        sourceRoot = Path(__file__).resolve().parents[1] / "virtual_cyton"
        invalidNames = []
        for sourceFile in sourceRoot.glob("*.py"):
            tree = ast.parse(sourceFile.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if not node.name.startswith("_") and "_" in node.name:
                        invalidNames.append(f"{sourceFile.name}:{node.name}")
        self.assertEqual(invalidNames, [])

    def test_configuration_validates_operational_limits(self):
        configuration = SimulationConfiguration(outputCount=4, speedMultiplier=2.0)
        self.assertEqual(configuration.outputCount, 4)
        with self.assertRaises(ValueError):
            SimulationConfiguration(outputCount=0)
        with self.assertRaises(ValueError):
            SignalParameters(mainsFrequency=125.0)

    def test_signalParameters_are_deterministic_and_controllable(self):
        quiet = SignalParameters(noiseScale=0.0, artifactScale=0.0)
        loud = SignalParameters(noiseScale=2.0, artifactScale=2.0)
        self.assertEqual(
            syntheticChannels(500, parameters=quiet),
            syntheticChannels(500, parameters=quiet),
        )
        self.assertNotEqual(
            syntheticChannels(500, parameters=quiet),
            syntheticChannels(500, parameters=loud),
        )

    def test_packet_round_trip(self):
        values = [0, 1, -1, 8_388_607, -8_388_608, 12345, -54321, 42]
        packet = buildPacket(258, values)
        number, decoded, accel = decodePacket(packet)
        self.assertEqual(len(packet), PACKET_SIZE)
        self.assertEqual(number, 2)
        self.assertEqual(decoded, values)
        self.assertEqual(accel, (0, 0, 1000))

    def test_virtual_port_starts_on_b(self):
        device = VirtualCyton()
        worker = threading.Thread(target=device.run, daemon=True)
        worker.start()
        fd = os.open(device.port, os.O_RDWR | os.O_NOCTTY)
        tty.setraw(fd)
        os.write(fd, b"b")
        packet = bytearray()
        deadline = time.monotonic() + 1
        while len(packet) < PACKET_SIZE and time.monotonic() < deadline:
            packet.extend(os.read(fd, PACKET_SIZE - len(packet)))
        os.write(fd, b"s")
        os.close(fd)
        device.running = False
        worker.join(timeout=1)
        device.close()
        self.assertEqual(len(packet), PACKET_SIZE)
        decodePacket(bytes(packet))

    def test_multiple_outputs_receive_identical_packets(self):
        device = VirtualCyton(outputCount=4)
        worker = threading.Thread(target=device.run, daemon=True)
        worker.start()
        descriptors = [os.open(port.portName, os.O_RDWR | os.O_NOCTTY) for port in device.publishedPorts]
        try:
            for descriptor in descriptors:
                tty.setraw(descriptor)
            os.write(descriptors[0], b"b")
            packets = [os.read(descriptor, PACKET_SIZE) for descriptor in descriptors]
            self.assertTrue(all(packet == packets[0] for packet in packets[1:]))
        finally:
            for descriptor in descriptors:
                os.close(descriptor)
            device.running = False
            worker.join(timeout=1)
            device.close()

    def test_daisy_interleaves_lower_and_upper_channels(self):
        odd_number, lower, _ = decodePacket(buildDaisyPacket(1))
        even_number, upper, _ = decodePacket(buildDaisyPacket(2))

        self.assertEqual(odd_number, 1)
        self.assertEqual(even_number, 2)
        self.assertEqual(lower, syntheticChannels(0, channelOffset=0))
        self.assertEqual(upper, syntheticChannels(0, channelOffset=8))
        self.assertEqual(len(lower + upper), 16)

        _, next_lower, _ = decodePacket(buildDaisyPacket(3))
        _, next_upper, _ = decodePacket(buildDaisyPacket(4))
        self.assertEqual(next_lower, syntheticChannels(2, channelOffset=0))
        self.assertEqual(next_upper, syntheticChannels(2, channelOffset=8))

    def test_virtual_daisy_starts_with_lower_bank(self):
        device = VirtualCyton(board="daisy")
        self.assertEqual(device.sampleIndex, 1)
        device.close()

    def test_full_port_buffer_does_not_crash(self):
        device = VirtualCyton()
        try:
            with mock.patch("virtual_cyton.simulator.os.write", side_effect=BlockingIOError):
                self.assertFalse(device.writeToPorts(b"packet"))
        finally:
            device.close()

    def test_realistic_profile_is_deterministic_and_differs_from_basic(self):
        first = syntheticChannels(500, profile="realistic")
        repeated = syntheticChannels(500, profile="realistic")
        basic = syntheticChannels(500, profile="basic")

        self.assertEqual(first, repeated)
        self.assertNotEqual(first, basic)
        self.assertEqual(len(first), 8)

    def test_realistic_profile_contains_spatially_weighted_blink(self):
        blink_sample = round(2.0 * 250)
        values = syntheticChannels(blink_sample, profile="realistic")
        self.assertGreater(values[0], values[7])


if __name__ == "__main__":
    unittest.main()
