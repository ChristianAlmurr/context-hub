import sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import money, report


class Shop(unittest.TestCase):
    def test_shown(self):
        self.assertEqual(money.shown(1205), "12.05")

    def test_total(self):
        self.assertEqual(report.total([(0, 100), (1, 250)]), 350)

    def test_total_of_nothing(self):
        self.assertEqual(report.total([]), 0)

    def test_add(self):
        self.assertEqual(money.add(100, 250, 5), 355)


if __name__ == "__main__":
    unittest.main()
