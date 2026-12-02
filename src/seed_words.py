#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 2026-10-21 - 스마트보카 - 공개 단어 목록(CSV)을 DB에 1회 적재 (NFR-05)
#   2026-12-02: 앱 시작 시 빠진 기초 단어를 자동 적재 (seed_missing_words, 서버 이미지용)
# 파일 위치: src/seed_words.py
#
# 사용법: python src/seed_words.py [CSV 경로]
# CSV 열: english, meaning, example (UTF-8, example은 선택)

import csv
import hashlib
import sys
from pathlib import Path

import db
import word_service

DEFAULT_CSV_PATH = db.PROJECT_ROOT / "data" / "words_public.csv"


def load_words(conn, csv_path):
    """CSV를 읽어 단어를 등록하고 (등록 수, 중복 건너뜀 수, 잘못된 행 수)를 돌려준다."""
    added = skipped = invalid = 0
    with open(csv_path, encoding="utf-8-sig", newline="") as csv_file:
        for row in csv.DictReader(csv_file):
            try:
                word_service.add_word(
                    conn,
                    row.get("english", ""),
                    row.get("meaning", ""),
                    row.get("example"),
                )
                added += 1
            except word_service.DuplicateWordError:
                skipped += 1
            except word_service.WordError:
                invalid += 1
    return added, skipped, invalid


BASIC_WORDS_DIGEST_KEY = "basic_words_sha256"


def seed_missing_words(conn, csv_path=DEFAULT_CSV_PATH):
    """기초 단어 목록이 바뀌었을 때 DB에 없는 단어만 넣고, 넣은 수를 돌려준다.

    완료 표시에는 적재한 목록 파일의 해시를 남긴다. 목록이 그대로면 아무것도 하지 않으므로
    학생이 지운 기초 단어는 앱을 다시 켜도 되살아나지 않는다. 목록 파일이 바뀌면 한 번 더 빠진 단어를 채운다.
    단, DB에 단어가 하나도 없으면 완료 표시와 상관없이 목록 전체를 다시 채운다.
    이미 있는 단어(뜻 포함)는 덮어쓰지 않는다. 파일이 없으면 0을 돌려준다.
    """
    path = Path(csv_path)
    if not path.exists():
        return 0
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    done = conn.execute("SELECT value FROM app_meta WHERE key = ?", (BASIC_WORDS_DIGEST_KEY,)).fetchone()
    word_count = conn.execute("SELECT COUNT(*) FROM word").fetchone()[0]
    if word_count > 0 and done is not None and done[0] == digest:
        return 0
    added, _skipped, _invalid = load_words(conn, path)
    with conn:
        conn.execute(
            "INSERT OR REPLACE INTO app_meta (key, value) VALUES (?, ?)",
            (BASIC_WORDS_DIGEST_KEY, digest),
        )
    return added


def main(argv):
    csv_path = Path(argv[1]) if len(argv) > 1 else DEFAULT_CSV_PATH
    if not csv_path.exists():
        print(f"단어 목록 파일이 없습니다: {csv_path}")
        return 1
    conn = db.connect()
    added, skipped, invalid = load_words(conn, csv_path)
    print(f"등록 {added}개, 중복 건너뜀 {skipped}개, 잘못된 행 {invalid}개")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
