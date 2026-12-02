#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 2026-11-25 - 스마트보카 - 단어 검색과 CSV 가져오기 단위 테스트 (VOCA-FR-003, VOCA-FR-004)
# 파일 위치: tests/test_word_import_search.py

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import db  # noqa: E402
import word_service  # noqa: E402

SAMPLE_CSV = Path(__file__).resolve().parent.parent / "data" / "words_public.csv"


class WordSearchImportTest(unittest.TestCase):
    def setUp(self):
        self.conn = db.connect(db.MEMORY_DB)
        word_service.add_word(self.conn, "apple", "사과")
        word_service.add_word(self.conn, "banana", "바나나")

    def tearDown(self):
        self.conn.close()

    def test_search_matches_english_or_meaning(self):
        # FR-004: 영단어 또는 뜻에 포함된 단어를 찾는다 (대소문자 무시)
        self.assertEqual([row["english"] for row in word_service.list_words(self.conn, "APP")], ["apple"])
        self.assertEqual([row["english"] for row in word_service.list_words(self.conn, "바나")], ["banana"])

    def test_search_escapes_wildcards(self):
        # % 와 _ 는 와일드카드가 아니라 문자로 취급한다
        self.assertEqual(word_service.list_words(self.conn, "%"), [])
        self.assertEqual(word_service.list_words(self.conn, "_"), [])

    def test_empty_query_returns_all_words(self):
        self.assertEqual(len(word_service.list_words(self.conn, "  ")), 2)

    def test_import_accepts_bom_and_english_headers(self):
        # FR-003: UTF-8 BOM과 영문 머리글을 받는다
        raw = "﻿english,meaning,example\ncherry,체리,A cherry tree.\ngrape,포도,\n".encode("utf-8")
        result = word_service.import_words_csv(self.conn, raw)
        self.assertEqual(result, {"added": 2, "duplicate": 0, "invalid": 0})
        example = self.conn.execute("SELECT example FROM word WHERE english = 'cherry'").fetchone()[0]
        self.assertEqual(example, "A cherry tree.")

    def test_import_accepts_korean_headers(self):
        raw = "영단어,뜻\nlemon,레몬\n".encode("utf-8")
        self.assertEqual(word_service.import_words_csv(self.conn, raw)["added"], 1)

    def test_import_skips_duplicates_and_invalid_rows(self):
        # FR-003 중복 방침: 기존 단어는 건너뛰고 뜻을 덮어쓰지 않는다
        raw = "english,meaning\napple,애플\n,빈 영어\nkiwi,키위\n".encode("utf-8")
        result = word_service.import_words_csv(self.conn, raw)
        self.assertEqual(result, {"added": 1, "duplicate": 1, "invalid": 1})
        meaning = self.conn.execute("SELECT meaning FROM word WHERE english = 'apple'").fetchone()[0]
        self.assertEqual(meaning, "사과")

    def test_import_2000_rows_with_duplicates_and_invalid_row(self):
        # FR-003 증빙: 2,000행 CSV를 한 번에 가져오고, 중복 2행과 잘못된 행 1행을 세어 건너뛴다 (2026-12-02)
        lines = ["english,meaning"]
        lines += [f"word{index:04d},뜻{index:04d}" for index in range(2000)]
        lines += ["apple,애플", "banana,바나나 2", ",빈 영어"]
        raw = "\n".join(lines).encode("utf-8")
        result = word_service.import_words_csv(self.conn, raw)
        self.assertEqual(result, {"added": 2000, "duplicate": 2, "invalid": 1})
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM word").fetchone()[0], 2002)

    def test_import_rejects_missing_columns(self):
        with self.assertRaises(word_service.WordError):
            word_service.import_words_csv(self.conn, "word,mean\nx,y\n".encode("utf-8"))

    def test_import_rejects_non_utf8(self):
        with self.assertRaises(word_service.WordError):
            word_service.import_words_csv(self.conn, b"\xff\xfe\x00bad")

    def test_import_bundled_sample_file(self):
        # 저장소에 들어 있는 기초 단어 파일이 그대로 가져와진다
        raw = SAMPLE_CSV.read_bytes()
        result = word_service.import_words_csv(self.conn, raw)
        self.assertEqual(result["invalid"], 0)
        self.assertGreater(result["added"], 90)


class SeedIfEmptyTest(unittest.TestCase):
    # 기초 단어 중 DB에 없는 것만 넣는다 (2026-12-02)
    def setUp(self):
        self.conn = db.connect(db.MEMORY_DB)

    def tearDown(self):
        self.conn.close()

    def word_count(self):
        return self.conn.execute("SELECT COUNT(*) FROM word").fetchone()[0]

    def test_empty_db_gets_basic_words_once(self):
        import seed_words  # noqa: E402

        self.assertEqual(seed_words.seed_missing_words(self.conn), 200)
        self.assertEqual(seed_words.seed_missing_words(self.conn), 0)
        self.assertEqual(self.word_count(), 200)

    def test_deleted_basic_word_stays_deleted_after_restart(self):
        # 한 번 적재한 뒤 학생이 지운 기초 단어는 다시 켜도 되살아나지 않는다
        import seed_words  # noqa: E402

        seed_words.seed_missing_words(self.conn)
        word_id = self.conn.execute("SELECT id FROM word WHERE english = 'apple'").fetchone()[0]
        word_service.delete_word(self.conn, word_id)
        self.assertEqual(seed_words.seed_missing_words(self.conn), 0)
        self.assertEqual(self.word_count(), 199)
        remaining = self.conn.execute("SELECT COUNT(*) FROM word WHERE english = 'apple'").fetchone()[0]
        self.assertEqual(remaining, 0)

    def test_student_words_are_kept_and_missing_basic_words_are_added(self):
        # 학생이 직접 등록한 단어는 그대로 두고, 빠진 기초 단어만 채운다
        import seed_words  # noqa: E402

        word_service.add_word(self.conn, "zebra", "얼룩말")
        self.assertEqual(seed_words.seed_missing_words(self.conn), 200)
        self.assertEqual(self.word_count(), 201)

    def test_existing_basic_word_keeps_its_meaning(self):
        # 같은 영단어가 이미 있으면 뜻을 바꾸지 않는다
        import seed_words  # noqa: E402

        word_service.add_word(self.conn, "apple", "애플")
        self.assertEqual(seed_words.seed_missing_words(self.conn), 199)
        meaning = self.conn.execute("SELECT meaning FROM word WHERE english = 'apple'").fetchone()[0]
        self.assertEqual(meaning, "애플")

    def test_changed_list_adds_only_new_words_once(self):
        # 목록 파일이 바뀌면 새 단어만 한 번 더 채우고, 같은 목록이면 다시 채우지 않는다
        import seed_words  # noqa: E402

        list_dir = Path(tempfile.mkdtemp())
        first = list_dir / "first.csv"
        first.write_text("english,meaning\napple,사과\n", encoding="utf-8")
        second = list_dir / "second.csv"
        second.write_text("english,meaning\napple,사과\nkiwi,키위\n", encoding="utf-8")
        self.assertEqual(seed_words.seed_missing_words(self.conn, first), 1)
        self.assertEqual(seed_words.seed_missing_words(self.conn, second), 1)
        self.assertEqual(seed_words.seed_missing_words(self.conn, second), 0)
        self.assertEqual(self.word_count(), 2)

    def test_empty_db_is_refilled_even_after_a_first_seed(self):
        # 단어를 모두 지워 DB가 비면, 완료 표시가 있어도 기초 단어 200개를 다시 채운다
        import seed_words  # noqa: E402

        self.assertEqual(seed_words.seed_missing_words(self.conn), 200)
        self.conn.execute("DELETE FROM word")
        self.conn.commit()
        self.assertEqual(seed_words.seed_missing_words(self.conn), 200)
        self.assertEqual(self.word_count(), 200)

    def test_missing_csv_adds_nothing(self):
        import seed_words  # noqa: E402

        self.assertEqual(seed_words.seed_missing_words(self.conn, Path("no-such-file.csv")), 0)
        self.assertEqual(self.word_count(), 0)


if __name__ == "__main__":
    unittest.main()
