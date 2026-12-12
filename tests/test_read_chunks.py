"""services.concurrency.read_chunks: chunked reads run together, rows in order."""

import threading
import time

from services.concurrency import read_chunks


def test_rows_come_back_in_chunk_order():
    def fetch(part):
        time.sleep(0.01 * (5 - part[0] // 2))  # later chunks finish first
        return [x * 10 for x in part]
    assert read_chunks(fetch, list(range(10)), size=2) == [x * 10 for x in range(10)]


def test_chunks_overlap():
    started = threading.Barrier(3, timeout=5)  # fails unless all three run at once

    def fetch(part):
        started.wait()
        return part
    assert read_chunks(fetch, list(range(6)), size=2) == list(range(6))


def test_empty_and_none_pages():
    assert read_chunks(lambda part: None, [1, 2, 3], size=2) == []
    assert read_chunks(lambda part: part, [], size=2) == []


def test_default_chunk_size_is_200():
    sizes = []
    read_chunks(lambda part: sizes.append(len(part)) or [], list(range(450)))
    assert sorted(sizes) == [50, 200, 200]
