import os
import threading
import time
import tty
import unittest
from unittest import mock

from virtual_cyton.protocol import (
    PACKET_SIZE,
    build_daisy_packet,
    build_packet,
    decode_packet,
    synthetic_channels,
)
from virtual_cyton.simulator import VirtualCyton


class ProtocolTests(unittest.TestCase):
    def test_packet_round_trip(self):
        values = [0, 1, -1, 8_388_607, -8_388_608, 12345, -54321, 42]
        packet = build_packet(258, values)
        number, decoded, accel = decode_packet(packet)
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
        decode_packet(bytes(packet))

    def test_daisy_interleaves_lower_and_upper_channels(self):
        odd_number, lower, _ = decode_packet(build_daisy_packet(1))
        even_number, upper, _ = decode_packet(build_daisy_packet(2))

        self.assertEqual(odd_number, 1)
        self.assertEqual(even_number, 2)
        self.assertEqual(lower, synthetic_channels(0, channel_offset=0))
        self.assertEqual(upper, synthetic_channels(0, channel_offset=8))
        self.assertEqual(len(lower + upper), 16)

        _, next_lower, _ = decode_packet(build_daisy_packet(3))
        _, next_upper, _ = decode_packet(build_daisy_packet(4))
        self.assertEqual(next_lower, synthetic_channels(2, channel_offset=0))
        self.assertEqual(next_upper, synthetic_channels(2, channel_offset=8))

    def test_virtual_daisy_starts_with_lower_bank(self):
        device = VirtualCyton(board="daisy")
        self.assertEqual(device.sample_index, 1)
        device.close()

    def test_full_port_buffer_does_not_crash(self):
        device = VirtualCyton()
        try:
            with mock.patch("virtual_cyton.simulator.os.write", side_effect=BlockingIOError):
                self.assertFalse(device.write_to_port(b"packet"))
        finally:
            device.close()

    def test_realistic_profile_is_deterministic_and_differs_from_basic(self):
        first = synthetic_channels(500, profile="realistic")
        repeated = synthetic_channels(500, profile="realistic")
        basic = synthetic_channels(500, profile="basic")

        self.assertEqual(first, repeated)
        self.assertNotEqual(first, basic)
        self.assertEqual(len(first), 8)

    def test_realistic_profile_contains_spatially_weighted_blink(self):
        blink_sample = round(2.0 * 250)
        values = synthetic_channels(blink_sample, profile="realistic")
        self.assertGreater(values[0], values[7])


if __name__ == "__main__":
    unittest.main()
