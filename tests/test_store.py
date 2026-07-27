import time

import pytest

from scj.store import Store, document_row_from_profile, run_signature


def profile_record(path="1973/Kesavananda_Bharati_vs_State_Of_Kerala_on_24_April_1973_1.PDF"):
    return {
        "path": path,
        "year": 1973,
        "sha256": "a" * 64,
        "size": 1000,
        "pages": 3,
        "text_layer": "digital",
        "headnote_marker": True,
        "filename_parsed": True,
    }


@pytest.fixture
def store(tmp_path):
    with Store(tmp_path / "scj.db") as s:
        s.migrate()
        yield s


class TestMigrations:
    def test_migrate_from_zero_then_noop(self, tmp_path):
        with Store(tmp_path / "scj.db") as s:
            assert s.migrate() == ["0001_init.sql"]
            assert s.migrate() == []
            assert s.stats()["documents"] == 0


class TestDocuments:
    def test_profile_record_mapping_parses_filename(self):
        row = document_row_from_profile(profile_record())
        assert row["petitioner"] == "Kesavananda Bharati"
        assert row["respondent"] == "State Of Kerala"
        assert row["judgment_date"] == "1973-04-24"
        assert row["filename_suffix"] == 1

    def test_upsert_idempotent(self, store):
        row = document_row_from_profile(profile_record())
        store.upsert_documents([row])
        row["size"] = 2000
        store.upsert_documents([row])
        assert store.stats()["documents"] == 1
        doc = store.conn.execute("SELECT size FROM documents").fetchone()
        assert doc["size"] == 2000

    def test_bulk_insert_26k_under_10s(self, store):
        rows = [
            document_row_from_profile(
                profile_record(path=f"{1950 + i % 76}/Case_{i}_vs_State_on_1_May_1990.PDF")
            )
            for i in range(26_688)
        ]
        start = time.monotonic()
        store.upsert_documents(rows)
        elapsed = time.monotonic() - start
        assert store.stats()["documents"] == 26_688
        assert elapsed < 10, f"bulk insert took {elapsed:.1f}s"


class TestRuns:
    def test_signature_stable_across_key_order(self):
        a = run_signature("pymupdf", "1.24", {"x": 1, "y": 2})
        b = run_signature("pymupdf", "1.24", {"y": 2, "x": 1})
        c = run_signature("pymupdf", "1.25", {"x": 1, "y": 2})
        assert a == b != c

    def test_resume_set_shrinks_as_texts_land(self, store):
        rows = [
            document_row_from_profile(profile_record(path=f"1990/Doc_{i}_vs_X_on_1_May_1990.PDF"))
            for i in range(3)
        ]
        store.upsert_documents(rows)
        params = {"tool": "test"}
        signature = run_signature("t", "1", params)
        run_id = store.start_run("t", "1", params)
        assert len(store.docs_missing_text(signature)) == 3

        doc_id = store.document_id("1990/Doc_0_vs_X_on_1_May_1990.PDF")
        store.insert_texts(run_id, [{"doc_id": doc_id, "full_text": "text", "page_offsets": [0]}])
        missing = store.docs_missing_text(signature)
        assert len(missing) == 2
        assert all(r["path"] != "1990/Doc_0_vs_X_on_1_May_1990.PDF" for r in missing)
        store.finish_run(run_id, processed=1, flagged=0)
        run = store.conn.execute("SELECT * FROM extraction_runs").fetchone()
        assert run["finished_at"] is not None and run["docs_processed"] == 1


class TestProvenance:
    def test_second_run_keeps_old_rows_and_flips_active(self, store):
        store.upsert_documents([document_row_from_profile(profile_record())])
        doc_id = store.document_id(profile_record()["path"])

        run1 = store.start_run("pymupdf", "1.24", {})
        store.insert_texts(run1, [{"doc_id": doc_id, "full_text": "old text", "page_offsets": [0]}])
        run2 = store.start_run("pymupdf", "1.25", {})
        store.insert_texts(run2, [{"doc_id": doc_id, "full_text": "new text", "page_offsets": [0]}])

        assert store.stats()["doc_texts"] == 2  # old row intact
        active = store.conn.execute("SELECT active_run_id FROM documents").fetchone()
        assert active["active_run_id"] == run2

        current = store.current_text(profile_record()["path"])
        assert current["full_text"] == "new text"
        rows = store.conn.execute("SELECT count(*) AS n FROM current_texts").fetchone()
        assert rows["n"] == 1  # exactly one active text per doc


class TestParagraphCascade:
    def test_reinserting_text_cascades_stale_paragraphs(self, store):
        """REPLACE on a text version must not FK-fail; derived paragraphs die with it."""
        store.upsert_documents([document_row_from_profile(profile_record())])
        doc_id = store.document_id(profile_record()["path"])
        run_id = store.start_run("t", "1", {})
        store.insert_texts(
            run_id, [{"doc_id": doc_id, "full_text": "some text", "page_offsets": [0]}]
        )
        with store.conn:
            store.conn.execute(
                "INSERT INTO paragraphs (doc_id, run_id, seq, char_start, char_end, kind) "
                "VALUES (?, ?, 0, 0, 9, 'body')",
                (doc_id, run_id),
            )
        assert store.stats()["paragraphs"] == 1

        store.insert_texts(
            run_id, [{"doc_id": doc_id, "full_text": "revised text", "page_offsets": [0]}]
        )
        assert store.stats()["paragraphs"] == 0  # stale spans cascaded away
        assert store.current_text(profile_record()["path"])["full_text"] == "revised text"


class TestFts:
    def test_rebuild_and_search_tracks_active_text(self, store):
        store.upsert_documents([document_row_from_profile(profile_record())])
        doc_id = store.document_id(profile_record()["path"])
        run1 = store.start_run("t", "1", {})
        store.insert_texts(
            run1,
            [{"doc_id": doc_id, "full_text": "the basic structure doctrine", "page_offsets": [0]}],
        )
        assert store.rebuild_fts() == 1
        hits = store.fts_search("basic structure")
        assert [h["doc_id"] for h in hits] == [doc_id]

        run2 = store.start_run("t", "2", {})
        store.insert_texts(
            run2, [{"doc_id": doc_id, "full_text": "an unrelated phrase", "page_offsets": [0]}]
        )
        store.rebuild_fts()
        assert store.fts_search("basic structure") == []
        assert len(store.fts_search("unrelated")) == 1
