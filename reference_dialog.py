"""
参考图管理对话框
支持添加、删除、预览最多3张参考图
"""

import logging
from pathlib import Path
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, 
                            QPushButton, QFileDialog, QGroupBox, QGridLayout,
                            QMessageBox, QWidget, QScrollArea, QFrame)
from PyQt6.QtCore import Qt, pyqtSignal, QSize
from PyQt6.QtGui import QPixmap, QImage
from thumbnail_widgets import ThumbnailLabel


class ReferenceImageCard(QFrame):
    """参考图卡片组件"""
    
    delete_clicked = pyqtSignal(int)  # 发送索引
    
    def __init__(self, index, image_path, parent=None):
        super().__init__(parent)
        self.index = index
        self.image_path = image_path
        
        self.setFrameStyle(QFrame.Shape.Box)
        self.setStyleSheet("""
            ReferenceImageCard {
                border: 2px solid #ddd;
                border-radius: 8px;
                background-color: white;
                padding: 10px;
            }
            ReferenceImageCard:hover {
                border-color: #1976d2;
                background-color: #f5f9ff;
            }
        """)
        
        layout = QVBoxLayout(self)
        layout.setSpacing(8)
        
        # 缩略图
        self.thumbnail = ThumbnailLabel(image_path, size=(150, 150))
        layout.addWidget(self.thumbnail, alignment=Qt.AlignmentFlag.AlignCenter)
        
        # 文件名标签
        filename = Path(image_path).name
        if len(filename) > 20:
            filename = filename[:17] + "..."
        
        filename_label = QLabel(filename)
        filename_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        filename_label.setStyleSheet("font-size: 12px; color: #666;")
        filename_label.setWordWrap(True)
        layout.addWidget(filename_label)
        
        # 删除按钮
        delete_btn = QPushButton("🗑️ 删除")
        delete_btn.setStyleSheet("""
            QPushButton {
                background-color: #f44336;
                color: white;
                border: none;
                border-radius: 4px;
                padding: 6px 12px;
                font-size: 12px;
            }
            QPushButton:hover {
                background-color: #d32f2f;
            }
        """)
        delete_btn.clicked.connect(lambda: self.delete_clicked.emit(self.index))
        layout.addWidget(delete_btn)


class ReferenceImagesDialog(QDialog):
    """参考图管理对话框"""
    
    def __init__(self, group_number, initial_images=None, parent=None):
        super().__init__(parent)
        self.group_number = group_number
        self.reference_images = initial_images.copy() if initial_images else []
        self.max_images = 3
        
        self.setWindowTitle(f"{group_number} - 参考图管理")
        self.resize(700, 500)
        
        self.setup_ui()
        self.refresh_display()
    
    def setup_ui(self):
        """初始化UI"""
        layout = QVBoxLayout(self)
        
        # 标题
        title_label = QLabel(f"📸 {self.group_number} 参考图管理")
        title_label.setStyleSheet("""
            font-size: 18px;
            font-weight: bold;
            color: #1976d2;
            padding: 10px;
        """)
        layout.addWidget(title_label)
        
        # 说明文字
        info_label = QLabel(
            f"💡 最多可添加 <b>{self.max_images}</b> 张参考图\n"
            "参考图将用于角色识别和图片生成参考"
        )
        info_label.setStyleSheet("""
            font-size: 13px;
            color: #666;
            background-color: #e3f2fd;
            padding: 12px;
            border-radius: 6px;
            border-left: 4px solid #1976d2;
        """)
        layout.addWidget(info_label)
        
        # 参考图显示区域
        display_group = QGroupBox("当前参考图")
        display_group.setStyleSheet("""
            QGroupBox {
                font-size: 14px;
                font-weight: bold;
                border: 2px solid #ddd;
                border-radius: 8px;
                margin-top: 12px;
                padding-top: 15px;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 15px;
                padding: 0 5px;
            }
        """)
        display_layout = QVBoxLayout(display_group)
        
        # 滚动区域
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll_area.setStyleSheet("""
            QScrollArea {
                border: none;
                background-color: #fafafa;
            }
        """)
        
        self.images_container = QWidget()
        self.images_layout = QHBoxLayout(self.images_container)
        self.images_layout.setSpacing(15)
        self.images_layout.setContentsMargins(10, 10, 10, 10)
        self.images_layout.addStretch()
        
        scroll_area.setWidget(self.images_container)
        display_layout.addWidget(scroll_area)
        
        layout.addWidget(display_group, stretch=1)
        
        # 底部按钮区
        buttons_layout = QHBoxLayout()
        buttons_layout.setSpacing(10)
        
        # 添加按钮
        self.add_btn = QPushButton("➕ 添加参考图")
        self.add_btn.setStyleSheet("""
            QPushButton {
                background-color: #4caf50;
                color: white;
                border: none;
                border-radius: 6px;
                padding: 10px 20px;
                font-size: 14px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #45a049;
            }
            QPushButton:disabled {
                background-color: #ccc;
                color: #666;
            }
        """)
        self.add_btn.clicked.connect(self.add_reference_image)
        buttons_layout.addWidget(self.add_btn)
        
        buttons_layout.addStretch()
        
        # 完成按钮
        done_btn = QPushButton("✅ 完成")
        done_btn.setStyleSheet("""
            QPushButton {
                background-color: #1976d2;
                color: white;
                border: none;
                border-radius: 6px;
                padding: 10px 20px;
                font-size: 14px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #1565c0;
            }
        """)
        done_btn.clicked.connect(self.accept)
        buttons_layout.addWidget(done_btn)
        
        # 取消按钮
        cancel_btn = QPushButton("❌ 取消")
        cancel_btn.setStyleSheet("""
            QPushButton {
                background-color: #757575;
                color: white;
                border: none;
                border-radius: 6px;
                padding: 10px 20px;
                font-size: 14px;
            }
            QPushButton:hover {
                background-color: #616161;
            }
        """)
        cancel_btn.clicked.connect(self.reject)
        buttons_layout.addWidget(cancel_btn)
        
        layout.addLayout(buttons_layout)
    
    def refresh_display(self):
        """刷新显示"""
        # 清空现有显示
        while self.images_layout.count() > 1:  # 保留最后的stretch
            item = self.images_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        
        # 更新添加按钮状态
        self.add_btn.setEnabled(len(self.reference_images) < self.max_images)
        
        # 显示参考图
        if self.reference_images:
            for i, image_path in enumerate(self.reference_images):
                card = ReferenceImageCard(i, image_path)
                card.delete_clicked.connect(self.delete_reference_image)
                self.images_layout.insertWidget(i, card)
        else:
            # 空状态显示
            empty_label = QLabel("📭 暂无参考图\n点击「添加参考图」按钮开始添加")
            empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty_label.setStyleSheet("""
                font-size: 14px;
                color: #999;
                padding: 40px;
            """)
            self.images_layout.insertWidget(0, empty_label)
        
        # 更新窗口标题
        self.setWindowTitle(
            f"{self.group_number} - 参考图管理 ({len(self.reference_images)}/{self.max_images})"
        )
    
    def add_reference_image(self):
        """添加参考图"""
        if len(self.reference_images) >= self.max_images:
            QMessageBox.warning(
                self,
                "超出限制",
                f"最多只能添加 {self.max_images} 张参考图！\n请先删除现有参考图后再添加。"
            )
            return
        
        # 打开文件选择对话框
        file_paths, _ = QFileDialog.getOpenFileNames(
            self,
            "选择参考图",
            "",
            "图片文件 (*.png *.jpg *.jpeg *.bmp *.gif);;所有文件 (*.*)"
        )
        
        if not file_paths:
            return
        
        # 添加图片（限制数量）
        added_count = 0
        for file_path in file_paths:
            if len(self.reference_images) >= self.max_images:
                break
            
            # 检查是否已存在
            if file_path in self.reference_images:
                continue
            
            self.reference_images.append(file_path)
            added_count += 1
            logging.info(f"添加参考图: {file_path}")
        
        if added_count > 0:
            self.refresh_display()
            
            if len(self.reference_images) >= self.max_images:
                QMessageBox.information(
                    self,
                    "已达上限",
                    f"已添加 {added_count} 张参考图\n已达到最大数量限制（{self.max_images}张）"
                )
    
    def delete_reference_image(self, index):
        """删除参考图"""
        if 0 <= index < len(self.reference_images):
            image_path = self.reference_images[index]
            
            reply = QMessageBox.question(
                self,
                "确认删除",
                f"确定要删除这张参考图吗？\n\n{Path(image_path).name}",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
            )
            
            if reply == QMessageBox.StandardButton.Yes:
                del self.reference_images[index]
                logging.info(f"删除参考图: {image_path}")
                self.refresh_display()
    
    def get_reference_images(self):
        """获取参考图列表"""
        return self.reference_images.copy()


if __name__ == "__main__":
    # 测试代码
    import sys
    from PyQt6.QtWidgets import QApplication
    
    app = QApplication(sys.argv)
    
    dialog = ReferenceImagesDialog("G1", ["test1.png", "test2.png"])
    result = dialog.exec()
    
    if result == QDialog.DialogCode.Accepted:
        print("参考图:", dialog.get_reference_images())
    
    sys.exit(app.exec())

