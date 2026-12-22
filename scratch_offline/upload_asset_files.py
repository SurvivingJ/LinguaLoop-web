"""Upload a package's content files to the word-asset-content bucket (ADR-083).

    python3 scratch_offline/upload_asset_files.py OUT_DIR

Run BEFORE the package's SQL. Files are content-addressed and never
overwritten, so running it again is harmless.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from services import word_asset_content  # noqa: E402
from services.exercise_content.store import AlreadyExists  # noqa: E402


def upload(out_dir):
    """(uploaded, already there) for the files under ``out_dir``."""
    root = os.path.join(out_dir, 'word-asset-content')
    if not os.path.isdir(root):
        raise SystemExit(f'no content files under {root}')
    uploaded = present = 0
    for folder, _, names in os.walk(root):
        for name in sorted(names):
            full = os.path.join(folder, name)
            with open(full, 'rb') as fh:
                data = fh.read()
            try:
                word_asset_content.backend().put(os.path.relpath(full, root).replace(os.sep, '/'), data)
                uploaded += 1
            except AlreadyExists:
                present += 1
    return uploaded, present


if __name__ == '__main__':
    new, old = upload(sys.argv[1])
    print(f'{new} files uploaded, {old} already there')
