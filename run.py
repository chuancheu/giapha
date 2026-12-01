"""Chạy giapha trực tiếp từ thư mục dự án, không cần `pip install -e .`.

    python run.py              (hoặc: python run.py duong/dan/phaphe.gpa)

Vẫn cần cài thư viện một lần:  pip install cryptography PySide6-Essentials
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from giapha.ui.app import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
