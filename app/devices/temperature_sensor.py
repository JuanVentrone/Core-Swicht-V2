from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone

from pymodbus.client import ModbusSerialClient

from app.config import TemperatureChannelConfig, TemperatureModbusSettings
from app.devices.base import BaseDevice

logger = logging.getLogger("farm-control")


@dataclass
class TemperatureSnapshot:
    temperature_c: float | None
    ambient_temperature_c: float | None = None
    channels: dict[str, float] | None = None
    timestamp: str = ""
    source: str = ""


class TemperatureSensorDevice(BaseDevice):
    def __init__(self, settings: TemperatureModbusSettings) -> None:
        super().__init__(device_id="temperature-sensor", name="Temperature Sensor")
        self.settings = settings
        self._client: ModbusSerialClient | None = None
        self._lock = threading.Lock()
        self._reader_thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._last_snapshot: TemperatureSnapshot | None = None

    @property
    def last_snapshot(self) -> TemperatureSnapshot | None:
        with self._lock:
            return self._last_snapshot

    def initialize(self) -> None:
        self._stop_event.clear()
        self._reader_thread = threading.Thread(
            target=self._polling_loop,
            daemon=True,
            name="temperature-modbus-polling-thread",
        )
        self._reader_thread.start()

    def shutdown(self) -> None:
        self._stop_event.set()
        if self._reader_thread and self._reader_thread.is_alive():
            self._reader_thread.join(timeout=2)
        self._close_client()
        self._healthy = False

    def _build_client(self) -> ModbusSerialClient:
        return ModbusSerialClient(
            port=self.settings.port,
            baudrate=self.settings.baudrate,
            bytesize=self.settings.bytesize,
            stopbits=self.settings.stopbits,
            parity=self.settings.parity,
            timeout=self.settings.timeout,
        )

    def _ensure_client(self) -> ModbusSerialClient:
        if self._client is None:
            self._client = self._build_client()
        return self._client

    def _close_client(self) -> None:
        if self._client is None:
            return
        try:
            self._client.close()
        except Exception:
            pass
        self._client = None

    def _read_register_block(self, start_address: int, count: int) -> list[int]:
        client = self._ensure_client()
        if not client.connect():
            raise ConnectionError(f"Could not open Modbus serial port {self.settings.port}")
        response = client.read_holding_registers(address=start_address, count=count)
        if response.isError():
            raise OSError(f"Modbus error response: {response}")
        return list(response.registers)

    def _get_channel_values(self) -> dict[str, float]:
        values: dict[str, float] = {}
        channels = [channel for channel in self.settings.channels or [] if channel.enabled]
        if not channels:
            return values

        start_address = min(channel.register for channel in channels)
        end_address = max(channel.register for channel in channels)
        registers = self._read_register_block(start_address, end_address - start_address + 1)
        for channel in channels:
            raw_value = registers[channel.register - start_address]
            if raw_value >= 32768:
                raw_value -= 65536
            values[channel.name] = raw_value / (10 ** channel.decimals)
        return values

    def _read_snapshot(self) -> TemperatureSnapshot:
        channel_values = self._get_channel_values()
        primary_name = None
        primary_value = None

        if self.settings.channels:
            for channel in self.settings.channels:
                if channel.enabled:
                    primary_name = channel.name
                    primary_value = channel_values.get(channel.name)
                    break

        if primary_value is None and channel_values:
            primary_name, primary_value = next(iter(channel_values.items()))

        ambient_value = None
        for name, value in channel_values.items():
            if "ambiente" in name.lower() or name.lower() == "ambiente":
                ambient_value = value
                break

        if ambient_value is None:
            second_channel = None
            if self.settings.channels:
                for channel in self.settings.channels:
                    if channel.enabled and channel.name.lower() != (primary_name or "").lower():
                        second_channel = channel
                        break
            if second_channel is not None:
                ambient_value = channel_values.get(second_channel.name)

        return TemperatureSnapshot(
            temperature_c=primary_value,
            ambient_temperature_c=ambient_value,
            channels=channel_values,
            timestamp=datetime.now(timezone.utc).isoformat(),
            source="modbus_rtu_rs485_temperature",
        )

    def _polling_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                snapshot = self._read_snapshot()
                with self._lock:
                    self._last_snapshot = snapshot
                self._healthy = True
                self._last_error = ""
                time.sleep(self.settings.poll_interval_seconds)
            except Exception as exc:  # broad by design for serial/device failures
                logger.warning("Temperature RS485 read failed, attempting reconnect: %s", exc)
                self._healthy = False
                self._last_error = str(exc)
                self._close_client()
                time.sleep(self.settings.reconnect_delay_seconds)
