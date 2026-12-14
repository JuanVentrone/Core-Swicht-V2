from pathlib import Path

import app.event_logger as event_logger
from app.event_logger import log_system_event


def test_event_logger_creates_file_and_records_event(tmp_path, monkeypatch):
    log_path = tmp_path / "system_events.log"
    monkeypatch.setattr(event_logger, "LOG_DIR", tmp_path)
    monkeypatch.setattr(event_logger, "EVENT_LOG_PATH", log_path)

    log_system_event(
        action="OFF",
        reason="LOW_VOLTAGE",
        details={"L1": 210.0, "L2": 219.0, "L3": 218.0, "range": "210-240V"},
    )

    assert log_path.exists(), "Debe crearse el archivo de log del sistema"
    text = log_path.read_text(encoding="utf-8")
    assert "OFF" in text
    assert "LOW_VOLTAGE" in text
    assert "L1" in text


def test_read_recent_events_parses_event_and_respects_limit(tmp_path, monkeypatch):
    log_path = tmp_path / "system_events.log"
    log_path.write_text(
        "2026-09-28 09:29:19 | 2026-09-28 09:29:19 -0600 | "
        'ACTION=OFF | REASON=LOW_VOLTAGE | DETAILS={"L1":210.0,"L2":219.0,"L3":218.0}\n'
        "2026-09-28 09:30:19 | 2026-09-28 09:30:19 -0600 | "
        'ACTION=ON | REASON=VOLTAGE_RECOVERED | DETAILS={"L1":230.0}\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(event_logger, "EVENT_LOG_PATH", log_path)
    monkeypatch.setattr(event_logger, "LOG_DIR", tmp_path)

    events = event_logger.read_recent_events(limit=1)

    assert events == [
        {
            "timestamp": "2026-09-28 09:30:19 -0600",
            "action": "ON",
            "reason": "VOLTAGE_RECOVERED",
            "details": {"L1": 230.0},
        }
    ]
