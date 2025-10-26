"""
图片画廊对话框 - 支持多图浏览、切换、删除、导出等功能
"""
import os
import shutil
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QWidget, QScrollArea, QFrame, QFileDialog, QMessageBox
)
from PyQt6.QtCore import Qt, pyqtSignal, QSize
from PyQt6.QtGui import QPixmap, QKeyEvent
from thumbnail_widgets import ThumbnailLabel


class ImageGalleryDialog(QDialog):
    """
    图片画廊对话框
    
    功能：
    - 显示多张图片，支持左右切换
    - 缩略图快速导航
    - 删除不需要的图片
    - 导出选中的图片
    - 设置某张为主图（第一张）
    - 键盘快捷键支持
    """
    
    # 信号：当图片被删除或重新排序时发射
    images_changed = pyqtSignal(list)  # 新的图片路径列表
    
    def __init__(self, image_paths, current_index=0, parent=None):
        """
        初始化画廊对话框
        
        Args:
            image_paths: 图片路径列表
            current_index: 当前显示的图片索引
            parent: 父窗口
        """
        super().__init__(parent)
        self.image_paths = list(image_paths)  # 复制列表，避免外部修改
        self.current_index = current_index
        self.has_changes = False  # 标记是否有修改
        
        self.setWindowTitle("图片画廊")
        self.resize(1200, 800)
        
        self.setup_ui()
        self.load_current_image()
        
    def setup_ui(self):
        """设置UI布局"""
        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(10)
        main_layout.setContentsMargins(10, 10, 10, 10)
        
        # 1. 标题栏
        title_layout = QHBoxLayout()
        self.title_label = QLabel(f"图片画廊 - 共 {len(self.image_paths)} 张")
        self.title_label.setStyleSheet("""
            font-size: 18px;
            font-weight: bold;
            color: #2c3e50;
            padding: 10px;
        """)
        title_layout.addWidget(self.title_label)
        title_layout.addStretch()
        main_layout.addLayout(title_layout)
        
        # 2. 主显示区域（带左右箭头）
        display_layout = QHBoxLayout()
        display_layout.setSpacing(10)
        
        # 左箭头按钮
        self.prev_btn = QPushButton("◀")
        self.prev_btn.setFixedSize(50, 80)
        self.prev_btn.setStyleSheet("""
            QPushButton {
                background-color: #3498db;
                color: white;
                border: none;
                border-radius: 8px;
                font-size: 24px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #2980b9;
            }
            QPushButton:pressed {
                background-color: #21618c;
            }
            QPushButton:disabled {
                background-color: #bdc3c7;
            }
        """)
        self.prev_btn.clicked.connect(self.show_previous)
        display_layout.addWidget(self.prev_btn)
        
        # 大图显示区域
        image_container = QFrame()
        image_container.setFrameShape(QFrame.Shape.Box)
        image_container.setStyleSheet("""
            QFrame {
                background-color: #000;
                border: 2px solid #bdc3c7;
                border-radius: 8px;
            }
        """)
        image_layout = QVBoxLayout(image_container)
        image_layout.setContentsMargins(0, 0, 0, 0)
        
        self.image_label = QLabel()
        self.image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image_label.setStyleSheet("background-color: #000;")
        self.image_label.setMinimumSize(800, 500)
        image_layout.addWidget(self.image_label)
        
        display_layout.addWidget(image_container, stretch=1)
        
        # 右箭头按钮
        self.next_btn = QPushButton("▶")
        self.next_btn.setFixedSize(50, 80)
        self.next_btn.setStyleSheet("""
            QPushButton {
                background-color: #3498db;
                color: white;
                border: none;
                border-radius: 8px;
                font-size: 24px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #2980b9;
            }
            QPushButton:pressed {
                background-color: #21618c;
            }
            QPushButton:disabled {
                background-color: #bdc3c7;
            }
        """)
        self.next_btn.clicked.connect(self.show_next)
        display_layout.addWidget(self.next_btn)
        
        main_layout.addLayout(display_layout)
        
        # 3. 图片信息栏
        info_layout = QHBoxLayout()
        self.info_label = QLabel()
        self.info_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.info_label.setStyleSheet("""
            font-size: 14px;
            color: #34495e;
            padding: 5px;
        """)
        info_layout.addWidget(self.info_label)
        main_layout.addLayout(info_layout)
        
        # 4. 缩略图列表（横向滚动）
        thumbnails_label = QLabel("缩略图导航：")
        thumbnails_label.setStyleSheet("font-size: 12px; color: #7f8c8d;")
        main_layout.addWidget(thumbnails_label)
        
        # 创建滚动区域
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll_area.setMaximumHeight(120)
        scroll_area.setStyleSheet("""
            QScrollArea {
                border: 1px solid #bdc3c7;
                border-radius: 5px;
                background-color: #ecf0f1;
            }
        """)
        
        thumbnails_widget = QWidget()
        self.thumbnails_layout = QHBoxLayout(thumbnails_widget)
        self.thumbnails_layout.setSpacing(10)
        self.thumbnails_layout.setContentsMargins(10, 10, 10, 10)
        
        scroll_area.setWidget(thumbnails_widget)
        main_layout.addWidget(scroll_area)
        
        # 创建缩略图
        self.thumbnail_frames = []
        self.create_thumbnails()
        
        # 5. 操作按钮栏
        buttons_layout = QHBoxLayout()
        buttons_layout.setSpacing(10)
        
        # 删除按钮
        self.delete_btn = QPushButton("🗑️ 删除当前")
        self.delete_btn.setStyleSheet("""
            QPushButton {
                background-color: #e74c3c;
                color: white;
                border: none;
                border-radius: 5px;
                padding: 10px 20px;
                font-size: 14px;
            }
            QPushButton:hover {
                background-color: #c0392b;
            }
        """)
        self.delete_btn.clicked.connect(self.delete_current)
        buttons_layout.addWidget(self.delete_btn)
        
        # 导出按钮
        self.export_btn = QPushButton("💾 导出")
        self.export_btn.setStyleSheet("""
            QPushButton {
                background-color: #3498db;
                color: white;
                border: none;
                border-radius: 5px;
                padding: 10px 20px;
                font-size: 14px;
            }
            QPushButton:hover {
                background-color: #2980b9;
            }
        """)
        self.export_btn.clicked.connect(self.export_current)
        buttons_layout.addWidget(self.export_btn)
        
        # 设为主图按钮
        self.set_main_btn = QPushButton("⭐ 设为主图")
        self.set_main_btn.setStyleSheet("""
            QPushButton {
                background-color: #f39c12;
                color: white;
                border: none;
                border-radius: 5px;
                padding: 10px 20px;
                font-size: 14px;
            }
            QPushButton:hover {
                background-color: #e67e22;
            }
        """)
        self.set_main_btn.clicked.connect(self.set_as_main)
        buttons_layout.addWidget(self.set_main_btn)
        
        buttons_layout.addStretch()
        
        # 快捷键提示
        shortcut_label = QLabel("快捷键: ← → 切换 | Del 删除 | Esc 关闭")
        shortcut_label.setStyleSheet("font-size: 11px; color: #95a5a6;")
        buttons_layout.addWidget(shortcut_label)
        
        # 关闭按钮
        close_btn = QPushButton("关闭")
        close_btn.setStyleSheet("""
            QPushButton {
                background-color: #95a5a6;
                color: white;
                border: none;
                border-radius: 5px;
                padding: 10px 30px;
                font-size: 14px;
            }
            QPushButton:hover {
                background-color: #7f8c8d;
            }
        """)
        close_btn.clicked.connect(self.close_dialog)
        buttons_layout.addWidget(close_btn)
        
        main_layout.addLayout(buttons_layout)
        
    def create_thumbnails(self):
        """创建缩略图"""
        # 清空旧的缩略图
        for frame in self.thumbnail_frames:
            self.thumbnails_layout.removeWidget(frame)
            frame.deleteLater()
        self.thumbnail_frames.clear()
        
        # 创建新的缩略图
        for i, img_path in enumerate(self.image_paths):
            frame = QFrame()
            frame.setFrameShape(QFrame.Shape.Box)
            frame.setCursor(Qt.CursorShape.PointingHandCursor)
            frame.setFixedSize(90, 90)
            
            frame_layout = QVBoxLayout(frame)
            frame_layout.setContentsMargins(2, 2, 2, 2)
            frame_layout.setSpacing(0)
            
            # 使用ThumbnailLabel显示缩略图
            thumb_label = QLabel()
            thumb_label.setFixedSize(80, 80)
            thumb_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            thumb_label.setStyleSheet("background-color: #2c3e50;")
            
            # 加载缩略图
            if os.path.exists(img_path):
                pixmap = QPixmap(img_path)
                if not pixmap.isNull():
                    scaled_pixmap = pixmap.scaled(
                        80, 80,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation
                    )
                    thumb_label.setPixmap(scaled_pixmap)
            
            frame_layout.addWidget(thumb_label)
            
            # 绑定点击事件
            frame.mousePressEvent = lambda event, idx=i: self.jump_to(idx)
            
            self.thumbnails_layout.addWidget(frame)
            self.thumbnail_frames.append(frame)
        
        self.thumbnails_layout.addStretch()
        
    def update_thumbnail_selection(self):
        """更新缩略图选中状态"""
        for i, frame in enumerate(self.thumbnail_frames):
            if i == self.current_index:
                # 选中状态
                frame.setStyleSheet("""
                    QFrame {
                        border: 3px solid #3498db;
                        border-radius: 5px;
                        background-color: #ecf0f1;
                    }
                """)
            else:
                # 未选中状态
                frame.setStyleSheet("""
                    QFrame {
                        border: 1px solid #bdc3c7;
                        border-radius: 5px;
                        background-color: transparent;
                    }
                    QFrame:hover {
                        border: 2px solid #95a5a6;
                        background-color: #f8f9fa;
                    }
                """)
    
    def load_current_image(self):
        """加载当前图片"""
        if not self.image_paths:
            self.image_label.setText("没有图片")
            self.image_label.setStyleSheet("color: white; font-size: 16px;")
            self.update_controls()
            return
        
        img_path = self.image_paths[self.current_index]
        
        if os.path.exists(img_path):
            pixmap = QPixmap(img_path)
            if not pixmap.isNull():
                # 缩放到适合显示区域
                label_size = self.image_label.size()
                scaled_pixmap = pixmap.scaled(
                    label_size.width() - 20,
                    label_size.height() - 20,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation
                )
                self.image_label.setPixmap(scaled_pixmap)
            else:
                self.image_label.setText("图片加载失败")
                self.image_label.setStyleSheet("color: #e74c3c; font-size: 16px;")
        else:
            self.image_label.setText("图片不存在")
            self.image_label.setStyleSheet("color: #e74c3c; font-size: 16px;")
        
        # 更新信息
        filename = os.path.basename(img_path)
        self.info_label.setText(
            f"第 {self.current_index + 1} / {len(self.image_paths)} 张 - {filename}"
        )
        
        # 更新标题
        self.title_label.setText(f"图片画廊 - 共 {len(self.image_paths)} 张")
        
        # 更新缩略图选中状态
        self.update_thumbnail_selection()
        
        # 更新按钮状态
        self.update_controls()
    
    def update_controls(self):
        """更新控件状态"""
        # 更新左右箭头按钮
        self.prev_btn.setEnabled(self.current_index > 0)
        self.next_btn.setEnabled(self.current_index < len(self.image_paths) - 1)
        
        # 更新删除按钮
        self.delete_btn.setEnabled(len(self.image_paths) > 0)
        
        # 更新导出和设为主图按钮
        self.export_btn.setEnabled(len(self.image_paths) > 0)
        self.set_main_btn.setEnabled(self.current_index > 0)  # 已经是第一张时不可用
    
    def show_previous(self):
        """显示上一张"""
        if self.current_index > 0:
            self.current_index -= 1
            self.load_current_image()
    
    def show_next(self):
        """显示下一张"""
        if self.current_index < len(self.image_paths) - 1:
            self.current_index += 1
            self.load_current_image()
    
    def jump_to(self, index):
        """跳转到指定索引"""
        if 0 <= index < len(self.image_paths):
            self.current_index = index
            self.load_current_image()
    
    def delete_current(self):
        """删除当前图片"""
        if not self.image_paths:
            return
        
        # 确认对话框
        current_file = os.path.basename(self.image_paths[self.current_index])
        reply = QMessageBox.question(
            self,
            "确认删除",
            f"确定要删除图片 '{current_file}' 吗？\n\n此操作将删除本地文件，无法撤销！",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        
        if reply == QMessageBox.StandardButton.Yes:
            try:
                # 删除文件
                img_path = self.image_paths[self.current_index]
                if os.path.exists(img_path):
                    os.remove(img_path)
                
                # 从列表中移除
                self.image_paths.pop(self.current_index)
                self.has_changes = True
                
                # 如果没有图片了，关闭对话框
                if not self.image_paths:
                    QMessageBox.information(self, "提示", "所有图片已删除，画廊将关闭。")
                    self.close_dialog()
                    return
                
                # 调整当前索引
                if self.current_index >= len(self.image_paths):
                    self.current_index = len(self.image_paths) - 1
                
                # 重新创建缩略图
                self.create_thumbnails()
                
                # 加载新的当前图片
                self.load_current_image()
                
                QMessageBox.information(self, "成功", f"图片 '{current_file}' 已删除。")
                
            except Exception as e:
                QMessageBox.critical(self, "错误", f"删除图片失败：{str(e)}")
    
    def export_current(self):
        """导出当前图片"""
        if not self.image_paths:
            return
        
        current_path = self.image_paths[self.current_index]
        current_file = os.path.basename(current_path)
        
        # 打开文件保存对话框
        save_path, _ = QFileDialog.getSaveFileName(
            self,
            "导出图片",
            current_file,
            "图片文件 (*.png *.jpg *.jpeg *.bmp)"
        )
        
        if save_path:
            try:
                shutil.copy2(current_path, save_path)
                QMessageBox.information(self, "成功", f"图片已导出到：\n{save_path}")
            except Exception as e:
                QMessageBox.critical(self, "错误", f"导出图片失败：{str(e)}")
    
    def set_as_main(self):
        """设置当前图片为主图（第一张）"""
        if self.current_index == 0:
            return
        
        # 确认对话框
        reply = QMessageBox.question(
            self,
            "确认设为主图",
            f"将此图片设为主图（显示在表格中的第一张）吗？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes
        )
        
        if reply == QMessageBox.StandardButton.Yes:
            # 将当前图片移到第一位
            current_path = self.image_paths.pop(self.current_index)
            self.image_paths.insert(0, current_path)
            self.current_index = 0
            self.has_changes = True
            
            # 重新创建缩略图
            self.create_thumbnails()
            
            # 刷新显示
            self.load_current_image()
            
            QMessageBox.information(self, "成功", "已设置为主图。")
    
    def close_dialog(self):
        """关闭对话框"""
        # 如果有修改，发射信号
        if self.has_changes:
            self.images_changed.emit(self.image_paths)
        self.accept()
    
    def keyPressEvent(self, event: QKeyEvent):
        """处理键盘事件"""
        if event.key() == Qt.Key.Key_Left or event.key() == Qt.Key.Key_A:
            self.show_previous()
        elif event.key() == Qt.Key.Key_Right or event.key() == Qt.Key.Key_D:
            self.show_next()
        elif event.key() == Qt.Key.Key_Delete:
            self.delete_current()
        elif event.key() == Qt.Key.Key_Escape:
            self.close_dialog()
        else:
            super().keyPressEvent(event)


