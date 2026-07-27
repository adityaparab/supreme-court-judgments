from pathlib import Path

from scj.settings import Settings


def test_defaults():
    s = Settings(_env_file=None)
    assert s.corpus_dir == Path("/home/adi/playground/Datasets/supreme_court_judgments")
    assert s.data_dir == Path("data")
    assert s.db_path == Path("data") / "scj.db"


def test_env_override(monkeypatch):
    monkeypatch.setenv("SCJ_DATA_DIR", "/somewhere/else")
    monkeypatch.setenv("SCJ_LLM_LOCAL_BASE_URL", "http://gb10:8000/v1")
    s = Settings(_env_file=None)
    assert s.data_dir == Path("/somewhere/else")
    assert s.db_path == Path("/somewhere/else/scj.db")
    assert s.llm_local_base_url == "http://gb10:8000/v1"
