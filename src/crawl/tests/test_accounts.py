"""Tests for account.v1 records and the committed account annotation files."""
import json
import unittest
from datetime import datetime, timezone
from pathlib import Path

from pydantic import ValidationError

from crawl import read_accounts
from schema import ACCOUNT_JSON_SCHEMA_PATH, AccountAnnotations, AccountRecord, account_fields, load_accounts

ACCOUNTS_DIR = Path(__file__).resolve().parents[3] / "data" / "accounts"
NOW = datetime(2026, 10, 12, tzinfo=timezone.utc)


def annotations(**kw):
    base = dict(subfield="llm_nlp", subfield_source="bio", role="professor", role_source="bio",
                affiliation="Test University", method="manual", annotator="test", annotated_at=NOW)
    return AccountAnnotations(**(base | kw))


class TestAccountSchema(unittest.TestCase):
    def test_controlled_vocabulary(self):
        with self.assertRaises(ValidationError):
            annotations(subfield="nlp")
        with self.assertRaises(ValidationError):
            annotations(role="Professor")

    def test_account_fields_join_by_id_then_handle(self):
        rec = AccountRecord(handle="Alice_ML", user_id="42", annotations=annotations())
        index = {"alice_ml": rec, "42": rec}
        self.assertEqual(account_fields({"author_id": "42", "author": "renamed"}, index)["author_role"], "professor")
        self.assertEqual(account_fields({"author_id": None, "author": "ALICE_ML"}, index)["author_subfield"], "llm_nlp")
        self.assertEqual(account_fields({"author_id": "7", "author": "nobody"}, index),
                         {"author_subfield": None, "author_role": None, "author_affiliation": None})

    def test_json_schema_file_is_current(self):
        committed = json.loads(ACCOUNT_JSON_SCHEMA_PATH.read_text(encoding="utf-8"))
        self.assertEqual(committed, AccountRecord.model_json_schema(), "run `python schema.py` to regenerate")


class TestCommittedAccountFiles(unittest.TestCase):
    """Every data/accounts/<list>.accounts.jsonl must validate and match its handle list."""

    def test_annotation_files_validate_and_match_lists(self):
        files = sorted(ACCOUNTS_DIR.glob("*.accounts.jsonl"))
        self.assertTrue(files, "no account annotation files found")
        for path in files:
            index = load_accounts(path)
            handles = {r.handle.lower() for r in index.values()}
            list_file = path.with_name(path.name.replace(".accounts.jsonl", ".txt"))
            if list_file.exists():
                self.assertEqual(handles, {h.lower() for h in read_accounts(list_file)}, path.name)
            for rec in index.values():
                self.assertIn(path.name.replace(".accounts.jsonl", ""), rec.lists)


if __name__ == "__main__":
    unittest.main()
