import unittest
from unittest.mock import Mock, patch

from app.config import ModbusSettings
from app.devices.industrial_multimeter import IndustrialMultimeterDevice


class IndustrialMultimeterTests(unittest.TestCase):
    def test_reads_nine_holding_registers_without_explicit_device_id(self):
        settings = ModbusSettings(port="/dev/ttyUSB0")
        device = IndustrialMultimeterDevice(settings)
        client = Mock()
        client.connect.return_value = True
        response = Mock()
        response.isError.return_value = False
        response.registers = [2311, 2309, 2314, 102, 98, 100, 6300, 95, 600]
        client.read_holding_registers.return_value = response

        with patch(
            "app.devices.industrial_multimeter.ModbusSerialClient",
            return_value=client,
        ):
            snapshot = device._read_snapshot()

        client.read_holding_registers.assert_called_once_with(0, count=9)
        client.close.assert_called_once()
        self.assertEqual(snapshot.v_l1, 231.1)
        self.assertEqual(snapshot.potencia_kw, 6.3)
        self.assertEqual(snapshot.factor_potencia, 95.0)
        self.assertEqual(snapshot.frecuencia, 60.0)


if __name__ == "__main__":
    unittest.main()