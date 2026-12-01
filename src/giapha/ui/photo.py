"""Xử lý ảnh chân dung: thu nhỏ, nén JPEG, mã hóa base64 để lưu cùng dữ liệu phả hệ."""

from __future__ import annotations

from ..i18n import tr

import base64
from functools import lru_cache

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
from PySide6.QtGui import QImage, QPixmap

from ..core.ops import MAX_PHOTO_CHARS

MAX_SIDE = 360                    # cạnh dài nhất sau khi thu nhỏ
QUALITIES = (85, 75, 65, 55, 45)
FILE_FILTER = tr("Ảnh (*.jpg *.jpeg *.png *.bmp *.webp *.gif);;Tất cả tệp (*)")


class PhotoError(Exception):
    pass


def encode_photo(image: QImage) -> str:
    """Thu nhỏ rồi nén tới khi vừa giới hạn kích thước. Ảnh trong suốt được đặt lên nền trắng."""
    if image.isNull():
        raise PhotoError(tr("Không đọc được ảnh này."))
    side = MAX_SIDE
    while side >= 80:
        img = image
        if max(img.width(), img.height()) > side:
            img = img.scaled(side, side, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        flat = QImage(img.size(), QImage.Format.Format_RGB32)
        flat.fill(Qt.GlobalColor.white)
        from PySide6.QtGui import QPainter
        painter = QPainter(flat)
        painter.drawImage(0, 0, img)
        painter.end()
        for quality in QUALITIES:
            data = QByteArray()
            buf = QBuffer(data)
            buf.open(QIODevice.OpenModeFlag.WriteOnly)
            flat.save(buf, "JPEG", quality)
            text = base64.b64encode(bytes(data)).decode("ascii")
            if len(text) <= MAX_PHOTO_CHARS:
                return text
        side = int(side * 0.8)
    raise PhotoError(tr("Ảnh quá phức tạp để lưu, hãy chọn ảnh khác."))


def load_photo_file(path: str) -> str:
    image = QImage(path)
    if image.isNull():
        raise PhotoError(tr("Không đọc được tệp ảnh. Hãy chọn tệp JPG, PNG, BMP, WEBP hoặc GIF."))
    return encode_photo(image)


@lru_cache(maxsize=512)
def pixmap_of(photo: str) -> QPixmap:
    pix = QPixmap()
    pix.loadFromData(base64.b64decode(photo), "JPEG")
    return pix
