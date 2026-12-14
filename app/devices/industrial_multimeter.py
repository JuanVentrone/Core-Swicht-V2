from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone

from pymodbus.client import ModbusSerialClient

from app.config import ModbusSettings
from app.devices.base import BaseDevice

logger = logging.getLogger("farm-control")


@dataclass
class MultimeterSnapshot:
    v_l1: float
    v_l2: float
    v_l3: float
    a_l1: float
    a_l2: float
    a_l3: float
    potencia_kw: float
    factor_potencia: float
    frecuencia: float
    timestamp: str
    source: str


class IndustrialMultimeterDevice(BaseDevice):
    def __init__(self, settings: ModbusSettings) -> None:
        super().__init__(device_id="industrial-multimeter", name="Industrial Multimeter")
        self.settings = settings
        self._client: ModbusSerialClient | None = None
        self._lock = threading.Lock()
        self._reader_thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._last_snapshot: MultimeterSnapshot | None = None

    @property
    def last_snapshot(self) -> MultimeterSnapshot | None:
        with self._lock:
            return self._last_snapshot

    def initialize(self) -> None:
        self._stop_event.clear()
        self._reader_thread = threading.Thread(
            target=self._polling_loop,
            daemon=True,
            name="modbus-polling-thread",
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

    def _read_register_block(self, start_address: int, count: int) -> list[int]:
        client = self._ensure_client()
        if not client.connect():
            raise ConnectionError(f"Could not open Modbus serial port {self.settings.port}")
        try:
            result = client.read_holding_registers(start_address, count=count)
            if result.isError():
                raise OSError(f"Modbus error response: {result}")
            return list(result.registers)
        finally:
            client.close()

    def _read_snapshot(self) -> MultimeterSnapshot:
        regs = self._read_register_block(0, 9)
        if len(regs) < 9:
            raise ValueError(f"Incomplete register block received: {len(regs)} values")

        return MultimeterSnapshot(
            v_l1=regs[0] / 10.0,
            v_l2=regs[1] / 10.0,
            v_l3=regs[2] / 10.0,
            a_l1=regs[3] / 10.0,
            a_l2=regs[4] / 10.0,
            a_l3=regs[5] / 10.0,
            potencia_kw=regs[6] / 1000.0,
            factor_potencia=float(regs[7]),
            frecuencia=regs[8] / 10.0,
            timestamp=datetime.now(timezone.utc).isoformat(),
            source="modbus_rtu_rs485",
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
                logger.warning("RS485 read failed, attempting reconnect: %s", exc)
                self._healthy = False
                self._last_error = str(exc)
                self._close_client()
                time.sleep(self.settings.reconnect_delay_seconds)
