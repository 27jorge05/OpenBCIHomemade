import unittest

from homemadeOpenBciGui.__main__ import runQuickCheck


class MainEntryPointTests(unittest.TestCase):
    def testQuickCheckRunsForCyton(self) -> None:
        self.assertEqual(runQuickCheck("cyton"), 0)

    def testQuickCheckRunsForDaisy(self) -> None:
        self.assertEqual(runQuickCheck("daisy"), 0)


if __name__ == "__main__":
    unittest.main()
