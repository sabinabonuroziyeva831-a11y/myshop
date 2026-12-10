import os, sys
import pytest

# orders modulini import qilishdan OLDIN test muhitini sozlaymiz: SQLite, soxta ombor manzili, trassirovkasiz
os.environ.pop("DATABASE_URL", None)
os.environ.pop("OTEL_EXPORTER_OTLP_ENDPOINT", None)
os.environ["INVENTORY_URL"] = "http://inventory.test"
os.environ["INVENTORY_RETRIES"] = "0"
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "orders"))

@pytest.fixture
def orders(tmp_path, monkeypatch):
    """Har bir test uchun alohida bo'sh SQLite bazasi bilan orders moduli."""
    import main
    monkeypatch.setenv("SQLITE_PATH", str(tmp_path / "test.db"))
    monkeypatch.setattr(main, "_schema_ok", False)
    return main
