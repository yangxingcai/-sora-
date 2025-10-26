"""
参考图管理对话框
支持添加、删除、预览最多5张参考图
"""

import logging
from pathlib import Path
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, 
                            QPushButton, QFileDialog, QGroupBox, QGridLayout,
                            QMessageBox, QWidget, QScrollArea, QFrame, QMenu)
from PyQt6.QtCore import Qt, pyqtSignal, QSize
from PyQt6.QtGui import QPixmap, QImage, QCursor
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
        self.max_images = 5
        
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
        self.add_btn.clicked.connect(self.show_add_menu)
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
    
    def show_add_menu(self):
        """显示添加菜单"""
        if len(self.reference_images) >= self.max_images:
            QMessageBox.warning(
                self,
                "超出限制",
                f"最多只能添加 {self.max_images} 张参考图！\n请先删除现有参考图后再添加。"
            )
            return
        
        # 创建菜单
        menu = QMenu(self)
        menu.setStyleSheet("""
            QMenu {
                background-color: white;
                border: 2px solid #1976d2;
                border-radius: 6px;
                padding: 5px;
            }
            QMenu::item {
                padding: 8px 20px;
                border-radius: 4px;
            }
            QMenu::item:selected {
                background-color: #e3f2fd;
                color: #1976d2;
            }
        """)
        
        # 从角色库选择
        library_action = menu.addAction("📚 从角色库选择")
        library_action.triggered.connect(self.add_from_library)
        
        # 从文件选择
        file_action = menu.addAction("📁 从文件选择")
        file_action.triggered.connect(self.add_from_file)
        
        # 显示菜单（在按钮下方）
        menu.exec(QCursor.pos())
    
    def add_from_library(self):
        """从角色库添加参考图"""
        try:
            # 尝试导入角色库
            from character_library import get_character_library
            
            library = get_character_library()
            all_characters = library.get_all_characters()
            
            if not all_characters:
                QMessageBox.information(
                    self,
                    "角色库为空",
                    "角色库中没有角色！\n\n请先在「角色库管理」中添加角色。"
                )
                return
            
            # 打开角色选择对话框
            dialog = CharacterSelectionDialog(library, self.max_images - len(self.reference_images), self)
            if dialog.exec() == QDialog.DialogCode.Accepted:
                selected_images = dialog.get_selected_images()
                
                if selected_images:
                    # 添加选中的图片
                    added_count = 0
                    for image_path in selected_images:
                        if len(self.reference_images) >= self.max_images:
                            break
                        
                        # 检查是否已存在
                        if image_path in self.reference_images:
                            continue
                        
                        self.reference_images.append(image_path)
                        added_count += 1
                        logging.info(f"从角色库添加参考图: {image_path}")
                    
                    if added_count > 0:
                        self.refresh_display()
                        QMessageBox.information(
                            self,
                            "添加成功",
                            f"已从角色库添加 {added_count} 张参考图！"
                        )
        
        except ImportError:
            QMessageBox.warning(
                self,
                "功能不可用",
                "角色库功能未安装！\n\n请确保 character_library.py 文件存在。"
            )
        except Exception as e:
            logging.error(f"从角色库添加参考图失败: {e}", exc_info=True)
            QMessageBox.critical(
                self,
                "错误",
                f"从角色库添加失败：\n{str(e)}"
            )
    
    def add_from_file(self):
        """从文件添加参考图"""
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
            logging.info(f"从文件添加参考图: {file_path}")
        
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


class CharacterSelectionDialog(QDialog):
    """角色选择对话框"""
    
    def __init__(self, character_library, max_selection=5, parent=None):
        super().__init__(parent)
        self.library = character_library
        self.max_selection = max_selection
        self.selected_images = []
        
        self.setWindowTitle("从角色库选择参考图")
        self.resize(900, 600)
        
        self.setup_ui()
    
    def setup_ui(self):
        """初始化UI"""
        layout = QVBoxLayout(self)
        
        # 标题
        title_label = QLabel(f"📚 选择角色参考图（最多 {self.max_selection} 张）")
        title_label.setStyleSheet("""
            font-size: 18px;
            font-weight: bold;
            color: #1976d2;
            padding: 10px;
        """)
        layout.addWidget(title_label)
        
        # 说明
        info_label = QLabel("💡 点击角色卡片选择/取消选择，选中的角色会高亮显示")
        info_label.setStyleSheet("""
            font-size: 13px;
            color: #666;
            background-color: #e3f2fd;
            padding: 10px;
            border-radius: 6px;
        """)
        layout.addWidget(info_label)
        
        # 滚动区域显示所有角色
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setStyleSheet("""
            QScrollArea {
                border: 2px solid #ddd;
                border-radius: 8px;
                background-color: #fafafa;
            }
        """)
        
        container = QWidget()
        self.characters_layout = QGridLayout(container)
        self.characters_layout.setSpacing(15)
        self.characters_layout.setContentsMargins(15, 15, 15, 15)
        
        # 加载所有角色
        all_characters = self.library.get_all_characters()
        row = 0
        col = 0
        max_cols = 4
        
        for character in all_characters:
            if character.image_paths:
                # 使用第一张图片
                image_path = character.image_paths[0]
                
                card = SelectableCharacterCard(character.name, image_path)
                card.clicked.connect(lambda path=image_path: self.toggle_selection(path))
                
                self.characters_layout.addWidget(card, row, col)
                
                col += 1
                if col >= max_cols:
                    col = 0
                    row += 1
        
        scroll_area.setWidget(container)
        layout.addWidget(scroll_area, stretch=1)
        
        # 选中计数标签
        self.selection_label = QLabel("已选中: 0 张")
        self.selection_label.setStyleSheet("""
            font-size: 14px;
            font-weight: bold;
            color: #1976d2;
            padding: 10px;
        """)
        layout.addWidget(self.selection_label)
        
        # 底部按钮
        buttons_layout = QHBoxLayout()
        
        confirm_btn = QPushButton("✅ 确认选择")
        confirm_btn.setStyleSheet("""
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
        """)
        confirm_btn.clicked.connect(self.accept)
        buttons_layout.addWidget(confirm_btn)
        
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
    
    def toggle_selection(self, image_path):
        """切换选择状态"""
        if image_path in self.selected_images:
            # 取消选择
            self.selected_images.remove(image_path)
            logging.info(f"取消选择: {image_path}")
        else:
            # 选择
            if len(self.selected_images) >= self.max_selection:
                QMessageBox.warning(
                    self,
                    "超出限制",
                    f"最多只能选择 {self.max_selection} 张图片！"
                )
                return
            
            self.selected_images.append(image_path)
            logging.info(f"选择: {image_path}")
        
        # 更新显示
        self.update_selection_display()
    
    def update_selection_display(self):
        """更新选择显示"""
        self.selection_label.setText(f"已选中: {len(self.selected_images)} 张")
        
        # 更新所有卡片的选中状态
        for i in range(self.characters_layout.count()):
            widget = self.characters_layout.itemAt(i).widget()
            if isinstance(widget, SelectableCharacterCard):
                widget.set_selected(widget.image_path in self.selected_images)
    
    def get_selected_images(self):
        """获取选中的图片路径"""
        return self.selected_images.copy()


class SelectableCharacterCard(QFrame):
    """可选择的角色卡片"""
    
    clicked = pyqtSignal()
    
    def __init__(self, character_name, image_path, parent=None):
        super().__init__(parent)
        self.character_name = character_name
        self.image_path = image_path
        self.is_selected = False
        
        self.setFixedSize(180, 220)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        
        self.setup_ui()
        self.update_style()
    
    def setup_ui(self):
        """初始化UI"""
        layout = QVBoxLayout(self)
        layout.setSpacing(8)
        layout.setContentsMargins(10, 10, 10, 10)
        
        # 缩略图
        self.thumbnail = ThumbnailLabel(self.image_path, size=(150, 150))
        layout.addWidget(self.thumbnail, alignment=Qt.AlignmentFlag.AlignCenter)
        
        # 角色名称
        name_label = QLabel(self.character_name)
        name_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        name_label.setWordWrap(True)
        name_label.setStyleSheet("""
            font-size: 12px;
            font-weight: bold;
            color: #333;
        """)
        layout.addWidget(name_label)
    
    def set_selected(self, selected):
        """设置选中状态"""
        self.is_selected = selected
        self.update_style()
    
    def update_style(self):
        """更新样式"""
        if self.is_selected:
            self.setStyleSheet("""
                SelectableCharacterCard {
                    border: 3px solid #4caf50;
                    border-radius: 8px;
                    background-color: #e8f5e9;
                }
            """)
        else:
            self.setStyleSheet("""
                SelectableCharacterCard {
                    border: 2px solid #ddd;
                    border-radius: 8px;
                    background-color: white;
                }
                SelectableCharacterCard:hover {
                    border-color: #1976d2;
                    background-color: #f5f9ff;
                }
            """)
    
    def mousePressEvent(self, event):
        """鼠标点击事件"""
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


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

