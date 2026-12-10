import pathlib
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class IrExplicitOnlyTest(unittest.TestCase):
    def test_boot_does_not_transmit_saved_ir_code(self):
        source = (ROOT / "IrController.cpp").read_text(encoding="utf-8")
        startup = source.split("bool IrController::begin()", 1)[1].split(
            "void IrController::poll", 1)[0]
        self.assertNotIn("autoReplayOnBoot();", startup)

    def test_legacy_auto_status_does_not_claim_boot_transmission(self):
        source = (ROOT / "IrController.cpp").read_text(encoding="utf-8")
        status = source.split("void IrController::printAutoStatus(", 1)[1].split(
            "void IrController::autoReplayOnBoot()", 1)[0]
        self.assertNotIn("every boot/reset/power restore sends", status)


if __name__ == "__main__":
    unittest.main()
