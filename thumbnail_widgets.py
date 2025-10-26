"""
缩略图组件模块
提供支持hover预览的缩略图显示功能
"""

from PyQt6.QtWidgets import QLabel, QWidget, QVBoxLayout, QDialog
from PyQt6.QtCore import Qt, pyqtSignal, QSize, QPoint
from PyQt6.QtGui import QPixmap, QImage, QPalette, QCursor
from pathlib import Path
import cv2
import numpy as np
from PIL import Image
import logging


class ImagePreviewDialog(QDialog):
    """图片预览对话框"""
    
    def __init__(self, image_path, title="图片预览", parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        
        # 加载图片
        pixmap = self.load_image(image_path)
        if pixmap:
            # 限制最大尺寸
            max_width = 800
            max_height = 600
            if pixmap.width() > max_width or pixmap.height() > max_height:
                pixmap = pixmap.scaled(max_width, max_height, 
                                      Qt.AspectRatioMode.KeepAspectRatio,
                                      Qt.TransformationMode.SmoothTransformation)
            
            # 创建标签显示图片
            self.image_label = QLabel()
            self.image_label.setPixmap(pixmap)
            self.image_label.setStyleSheet("""
                QLabel {
                    background-color: white;
                    border: 3px solid #1976d2;
                    border-radius: 8px;
                    padding: 5px;
                }
            """)
            
            layout = QVBoxLayout(self)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.addWidget(self.image_label)
            
            self.resize(pixmap.size())
    
    def load_image(self, image_path):
        """加载图片"""
        try:
            pixmap = QPixmap(str(image_path))
            if not pixmap.isNull():
                return pixmap
        except Exception as e:
            logging.error(f"加载图片失败: {image_path}, 错误: {e}")
        return None
    
    def mousePressEvent(self, event):
        """点击任意位置关闭"""
        self.close()
    
    def keyPressEvent(self, event):
        """按任意键关闭"""
        self.close()


class ThumbnailLabel(QLabel):
    """支持hover预览的缩略图标签"""
    
    clicked = pyqtSignal()
    
    def __init__(self, image_path=None, size=(120, 90), parent=None):
        super().__init__(parent)
        self.image_path = image_path
        self.thumbnail_size = size
        self.preview_dialog = None
        
        # 设置固定大小
        self.setFixedSize(*size)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setScaledContents(False)
        
        # 设置边框和背景
        self.setStyleSheet("""
            QLabel {
                border: 2px solid #ddd;
                border-radius: 4px;
                background-color: #f5f5f5;
            }
            QLabel:hover {
                border-color: #1976d2;
                background-color: #e3f2fd;
            }
        """)
        
        # 设置鼠标样式
        if image_path:
            self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            self.load_thumbnail()
        else:
            self.setText("无图片")
            self.setStyleSheet("""
                QLabel {
                    border: 2px dashed #ccc;
                    border-radius: 4px;
                    background-color: #fafafa;
                    color: #999;
                }
            """)
    
    def load_thumbnail(self):
        """加载并显示缩略图"""
        if not self.image_path:
            return
        
        try:
            # 使用PIL加载图片以保持宽高比
            img = Image.open(self.image_path)
            
            # 计算缩放比例
            img_width, img_height = img.size
            target_width, target_height = self.thumbnail_size
            
            scale = min(target_width / img_width, target_height / img_height)
            new_width = int(img_width * scale)
            new_height = int(img_height * scale)
            
            # 缩放图片
            img = img.resize((new_width, new_height), Image.Resampling.LANCZOS)
            
            # 转换为QPixmap
            if img.mode != 'RGB':
                img = img.convert('RGB')
            
            data = img.tobytes('raw', 'RGB')
            qimage = QImage(data, new_width, new_height, new_width * 3, QImage.Format.Format_RGB888)
            pixmap = QPixmap.fromImage(qimage)
            
            self.setPixmap(pixmap)
            self.setToolTip("点击查看大图\nHover预览")
            
        except Exception as e:
            logging.error(f"加载缩略图失败: {self.image_path}, 错误: {e}")
            self.setText("加载失败")
            self.setStyleSheet("""
                QLabel {
                    border: 2px solid #f44336;
                    border-radius: 4px;
                    background-color: #ffebee;
                    color: #d32f2f;
                }
            """)
    
    def enterEvent(self, event):
        """鼠标进入 - 显示预览"""
        if self.image_path and Path(self.image_path).exists():
            self.preview_dialog = ImagePreviewDialog(self.image_path, parent=self.window())
            
            # 获取屏幕尺寸
            screen = self.screen()
            screen_geometry = screen.availableGeometry()
            
            # 获取缩略图在屏幕上的位置
            thumbnail_pos = self.mapToGlobal(QPoint(0, 0))
            thumbnail_center_x = thumbnail_pos.x() + self.width() // 2
            thumbnail_center_y = thumbnail_pos.y() + self.height() // 2
            
            dialog_width = self.preview_dialog.width()
            dialog_height = self.preview_dialog.height()
            
            # 优先在缩略图右侧显示
            x = thumbnail_pos.x() + self.width() + 10
            y = thumbnail_center_y - dialog_height // 2
            
            # 如果右侧空间不够，尝试左侧
            if x + dialog_width > screen_geometry.right():
                x = thumbnail_pos.x() - dialog_width - 10
            
            # 如果左侧也不够，显示在缩略图上方或下方
            if x < screen_geometry.left():
                x = thumbnail_center_x - dialog_width // 2
                # 尝试上方
                y = thumbnail_pos.y() - dialog_height - 10
                # 如果上方不够，显示在下方
                if y < screen_geometry.top():
                    y = thumbnail_pos.y() + self.height() + 10
            
            # 确保Y坐标在屏幕范围内
            if y < screen_geometry.top():
                y = screen_geometry.top() + 10
            elif y + dialog_height > screen_geometry.bottom():
                y = screen_geometry.bottom() - dialog_height - 10
            
            # 确保X坐标在屏幕范围内
            if x < screen_geometry.left():
                x = screen_geometry.left() + 10
            elif x + dialog_width > screen_geometry.right():
                x = screen_geometry.right() - dialog_width - 10
            
            self.preview_dialog.move(x, y)
            self.preview_dialog.show()
        
        super().enterEvent(event)
    
    def leaveEvent(self, event):
        """鼠标离开 - 隐藏预览"""
        if self.preview_dialog:
            self.preview_dialog.close()
            self.preview_dialog = None
        super().leaveEvent(event)
    
    def mousePressEvent(self, event):
        """点击事件"""
        if event.button() == Qt.MouseButton.LeftButton:
            # 关闭hover预览
            if self.preview_dialog:
                self.preview_dialog.close()
                self.preview_dialog = None
            
            # 发送点击信号
            self.clicked.emit()
        super().mousePressEvent(event)
    
    def set_image(self, image_path):
        """设置新图片"""
        self.image_path = image_path
        if image_path:
            self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            self.load_thumbnail()
        else:
            self.clear()
            self.setText("无图片")
            self.setCursor(QCursor(Qt.CursorShape.ArrowCursor))


class ThumbnailWidget(QWidget):
    """缩略图组件（包含标签和额外信息）"""
    
    clicked = pyqtSignal()
    
    def __init__(self, image_path=None, label_text="", size=(120, 90), parent=None):
        super().__init__(parent)
        self.image_path = image_path
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        
        # 缩略图
        self.thumbnail_label = ThumbnailLabel(image_path, size)
        self.thumbnail_label.clicked.connect(self.clicked.emit)
        layout.addWidget(self.thumbnail_label, alignment=Qt.AlignmentFlag.AlignCenter)
        
        # 文本标签（可选）
        if label_text:
            self.text_label = QLabel(label_text)
            self.text_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.text_label.setStyleSheet("font-size: 11px; color: #666;")
            layout.addWidget(self.text_label)
    
    def set_image(self, image_path, label_text=None):
        """设置图片"""
        self.image_path = image_path
        self.thumbnail_label.set_image(image_path)
        if label_text and hasattr(self, 'text_label'):
            self.text_label.setText(label_text)


def load_thumbnail_from_cv2(cv_image, size=(120, 90)):
    """从OpenCV图像创建缩略图QPixmap
    
    Args:
        cv_image: OpenCV图像（BGR格式）
        size: 目标尺寸
    
    Returns:
        QPixmap对象
    """
    try:
        # BGR转RGB
        rgb_image = cv2.cvtColor(cv_image, cv2.COLOR_BGR2RGB)
        h, w = rgb_image.shape[:2]
        
        # 计算缩放比例
        scale = min(size[0] / w, size[1] / h)
        new_w = int(w * scale)
        new_h = int(h * scale)
        
        # 缩放
        resized = cv2.resize(rgb_image, (new_w, new_h), interpolation=cv2.INTER_AREA)
        
        # 转换为QPixmap
        h, w, ch = resized.shape
        bytes_per_line = ch * w
        qt_image = QImage(resized.data, w, h, bytes_per_line, QImage.Format.Format_RGB888)
        pixmap = QPixmap.fromImage(qt_image)
        
        return pixmap
        
    except Exception as e:
        logging.error(f"从OpenCV图像创建缩略图失败: {e}")
        return None


# 缩略图缓存
_thumbnail_cache = {}

def get_cached_thumbnail(image_path, size=(120, 90)):
    """获取缓存的缩略图
    
    Args:
        image_path: 图片路径
        size: 缩略图尺寸
    
    Returns:
        QPixmap对象
    """
    cache_key = f"{image_path}_{size[0]}x{size[1]}"
    
    if cache_key in _thumbnail_cache:
        return _thumbnail_cache[cache_key]
    
    # 加载并缓存
    try:
        img = Image.open(image_path)
        img_width, img_height = img.size
        
        scale = min(size[0] / img_width, size[1] / img_height)
        new_width = int(img_width * scale)
        new_height = int(img_height * scale)
        
        img = img.resize((new_width, new_height), Image.Resampling.LANCZOS)
        
        if img.mode != 'RGB':
            img = img.convert('RGB')
        
        data = img.tobytes('raw', 'RGB')
        qimage = QImage(data, new_width, new_height, new_width * 3, QImage.Format.Format_RGB888)
        pixmap = QPixmap.fromImage(qimage)
        
        _thumbnail_cache[cache_key] = pixmap
        return pixmap
        
    except Exception as e:
        logging.error(f"加载缓存缩略图失败: {image_path}, 错误: {e}")
        return None


def clear_thumbnail_cache():
    """清空缩略图缓存"""
    global _thumbnail_cache
    _thumbnail_cache.clear()
    logging.info("缩略图缓存已清空")


if __name__ == "__main__":
    # 测试代码
    import sys
    from PyQt6.QtWidgets import QApplication
    
    app = QApplication(sys.argv)
    
    # 测试窗口
    widget = ThumbnailWidget("test.png", "测试图片", (120, 90))
    widget.show()
    
    sys.exit(app.exec())

