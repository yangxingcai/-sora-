"""
角色库管理对话框
提供角色的增删改查UI
"""

import logging
from pathlib import Path
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, 
                            QPushButton, QFileDialog, QGroupBox, QGridLayout,
                            QMessageBox, QWidget, QScrollArea, QFrame,
                            QLineEdit, QListWidget, QListWidgetItem, QSplitter,
                            QTextEdit, QTableWidget, QTableWidgetItem,
                            QHeaderView, QAbstractItemView, QApplication)
from PyQt6.QtCore import Qt, pyqtSignal, QSize
from PyQt6.QtGui import QPixmap, QImage, QIcon
from character_library import Character, CharacterLibrary, get_character_library
from thumbnail_widgets import ThumbnailLabel


class CharacterCard(QFrame):
    """角色卡片组件"""
    
    clicked = pyqtSignal(str)  # 发送角色名
    edit_clicked = pyqtSignal(str)
    delete_clicked = pyqtSignal(str)
    
    def __init__(self, character: Character, parent=None):
        super().__init__(parent)
        self.character = character
        
        self.setFrameStyle(QFrame.Shape.Box)
        self.setStyleSheet("""
            CharacterCard {
                border: 2px solid #ddd;
                border-radius: 8px;
                background-color: white;
                padding: 10px;
            }
            CharacterCard:hover {
                border-color: #1976d2;
                background-color: #f5f9ff;
            }
        """)
        self.setFixedWidth(200)
        
        layout = QVBoxLayout(self)
        layout.setSpacing(8)
        
        # 角色名称
        name_label = QLabel(character.name)
        name_label.setStyleSheet("""
            font-size: 14px;
            font-weight: bold;
            color: #333;
        """)
        name_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        name_label.setWordWrap(True)
        layout.addWidget(name_label)
        
        # 缩略图（显示第一张）
        if character.image_paths:
            thumbnail = ThumbnailLabel(character.image_paths[0], size=(150, 150))
            thumbnail.clicked.connect(lambda: self.clicked.emit(character.name))
            layout.addWidget(thumbnail, alignment=Qt.AlignmentFlag.AlignCenter)
        else:
            placeholder = QLabel("📷\n暂无图片")
            placeholder.setFixedSize(150, 150)
            placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
            placeholder.setStyleSheet("""
                border: 2px dashed #ccc;
                border-radius: 4px;
                background-color: #fafafa;
                color: #999;
                font-size: 12px;
            """)
            layout.addWidget(placeholder)
        
        # 统计信息
        info_label = QLabel(
            f"📸 {len(character.image_paths)} 张图片\n"
            f"🔖 {len(character.tags)} 个标签\n"
            f"📊 使用 {character.usage_count} 次"
        )
        info_label.setStyleSheet("font-size: 11px; color: #666;")
        info_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(info_label)
        
        # 按钮
        buttons_layout = QHBoxLayout()
        buttons_layout.setSpacing(5)
        
        edit_btn = QPushButton("✏️")
        edit_btn.setFixedSize(35, 30)
        edit_btn.setToolTip("编辑角色")
        edit_btn.setStyleSheet("""
            QPushButton {
                background-color: #2196f3;
                color: white;
                border: none;
                border-radius: 4px;
            }
            QPushButton:hover {
                background-color: #1976d2;
            }
        """)
        edit_btn.clicked.connect(lambda: self.edit_clicked.emit(character.name))
        buttons_layout.addWidget(edit_btn)
        
        delete_btn = QPushButton("🗑️")
        delete_btn.setFixedSize(35, 30)
        delete_btn.setToolTip("删除角色")
        delete_btn.setStyleSheet("""
            QPushButton {
                background-color: #f44336;
                color: white;
                border: none;
                border-radius: 4px;
            }
            QPushButton:hover {
                background-color: #d32f2f;
            }
        """)
        delete_btn.clicked.connect(lambda: self.delete_clicked.emit(character.name))
        buttons_layout.addWidget(delete_btn)
        
        layout.addLayout(buttons_layout)


class CharacterEditDialog(QDialog):
    """角色编辑对话框"""
    
    def __init__(self, character: Character = None, parent=None):
        super().__init__(parent)
        self.character = character or Character(name="")
        self.is_new = (character is None)
        
        title = "新增角色" if self.is_new else f"编辑角色 - {self.character.name}"
        self.setWindowTitle(title)
        self.resize(700, 600)
        
        self.setup_ui()
        self.load_data()
    
    def setup_ui(self):
        """初始化UI"""
        layout = QVBoxLayout(self)
        
        # 基本信息
        basic_group = QGroupBox("基本信息")
        basic_layout = QGridLayout(basic_group)
        
        # 角色名称
        basic_layout.addWidget(QLabel("角色名称 *:"), 0, 0)
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("输入角色名称（必填）")
        basic_layout.addWidget(self.name_input, 0, 1)
        
        layout.addWidget(basic_group)
        
        # 别名
        alias_group = QGroupBox("别名（用于智能匹配）")
        alias_layout = QVBoxLayout(alias_group)
        
        alias_input_layout = QHBoxLayout()
        self.alias_input = QLineEdit()
        self.alias_input.setPlaceholderText("输入别名后按回车添加")
        self.alias_input.returnPressed.connect(self.add_alias)
        alias_input_layout.addWidget(self.alias_input)
        
        add_alias_btn = QPushButton("➕ 添加")
        add_alias_btn.clicked.connect(self.add_alias)
        alias_input_layout.addWidget(add_alias_btn)
        
        alias_layout.addLayout(alias_input_layout)
        
        self.alias_list = QListWidget()
        self.alias_list.setMaximumHeight(100)
        alias_layout.addWidget(self.alias_list)
        
        remove_alias_btn = QPushButton("🗑️ 删除选中")
        remove_alias_btn.clicked.connect(self.remove_alias)
        alias_layout.addWidget(remove_alias_btn)
        
        layout.addWidget(alias_group)
        
        # 标签
        tag_group = QGroupBox("标签（用于分类）")
        tag_layout = QVBoxLayout(tag_group)
        
        tag_input_layout = QHBoxLayout()
        self.tag_input = QLineEdit()
        self.tag_input.setPlaceholderText("输入标签后按回车添加")
        self.tag_input.returnPressed.connect(self.add_tag)
        tag_input_layout.addWidget(self.tag_input)
        
        add_tag_btn = QPushButton("➕ 添加")
        add_tag_btn.clicked.connect(self.add_tag)
        tag_input_layout.addWidget(add_tag_btn)
        
        tag_layout.addLayout(tag_input_layout)
        
        self.tag_list = QListWidget()
        self.tag_list.setMaximumHeight(100)
        tag_layout.addWidget(self.tag_list)
        
        remove_tag_btn = QPushButton("🗑️ 删除选中")
        remove_tag_btn.clicked.connect(self.remove_tag)
        tag_layout.addWidget(remove_tag_btn)
        
        layout.addWidget(tag_group)
        
        # 参考图
        image_group = QGroupBox("参考图")
        image_layout = QVBoxLayout(image_group)
        
        image_buttons_layout = QHBoxLayout()
        add_image_btn = QPushButton("➕ 添加图片")
        add_image_btn.clicked.connect(self.add_images)
        image_buttons_layout.addWidget(add_image_btn)
        
        remove_image_btn = QPushButton("🗑️ 删除选中")
        remove_image_btn.clicked.connect(self.remove_image)
        image_buttons_layout.addWidget(remove_image_btn)
        image_buttons_layout.addStretch()
        
        image_layout.addLayout(image_buttons_layout)
        
        self.image_list = QListWidget()
        self.image_list.setMaximumHeight(150)
        image_layout.addWidget(self.image_list)
        
        layout.addWidget(image_group)
        
        # 底部按钮
        buttons_layout = QHBoxLayout()
        buttons_layout.addStretch()
        
        save_btn = QPushButton("✅ 保存")
        save_btn.setStyleSheet("""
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
        save_btn.clicked.connect(self.save)
        buttons_layout.addWidget(save_btn)
        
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
    
    def load_data(self):
        """加载数据"""
        self.name_input.setText(self.character.name)
        
        for alias in self.character.aliases:
            self.alias_list.addItem(alias)
        
        for tag in self.character.tags:
            self.tag_list.addItem(tag)
        
        for img_path in self.character.image_paths:
            item = QListWidgetItem(Path(img_path).name)
            item.setData(Qt.ItemDataRole.UserRole, img_path)
            self.image_list.addItem(item)
    
    def add_alias(self):
        """添加别名"""
        alias = self.alias_input.text().strip()
        if alias:
            self.alias_list.addItem(alias)
            self.alias_input.clear()
    
    def remove_alias(self):
        """删除别名"""
        for item in self.alias_list.selectedItems():
            self.alias_list.takeItem(self.alias_list.row(item))
    
    def add_tag(self):
        """添加标签"""
        tag = self.tag_input.text().strip()
        if tag:
            self.tag_list.addItem(tag)
            self.tag_input.clear()
    
    def remove_tag(self):
        """删除标签"""
        for item in self.tag_list.selectedItems():
            self.tag_list.takeItem(self.tag_list.row(item))
    
    def add_images(self):
        """添加图片"""
        file_paths, _ = QFileDialog.getOpenFileNames(
            self,
            "选择参考图",
            "",
            "图片文件 (*.png *.jpg *.jpeg *.bmp *.gif);;所有文件 (*.*)"
        )
        
        for file_path in file_paths:
            item = QListWidgetItem(Path(file_path).name)
            item.setData(Qt.ItemDataRole.UserRole, file_path)
            self.image_list.addItem(item)
    
    def remove_image(self):
        """删除图片"""
        for item in self.image_list.selectedItems():
            self.image_list.takeItem(self.image_list.row(item))
    
    def save(self):
        """保存"""
        name = self.name_input.text().strip()
        if not name:
            QMessageBox.warning(self, "警告", "角色名称不能为空！")
            return
        
        # 收集数据
        self.character.name = name
        
        self.character.aliases = []
        for i in range(self.alias_list.count()):
            self.character.aliases.append(self.alias_list.item(i).text())
        
        self.character.tags = []
        for i in range(self.tag_list.count()):
            self.character.tags.append(self.tag_list.item(i).text())
        
        self.character.image_paths = []
        for i in range(self.image_list.count()):
            self.character.image_paths.append(
                self.image_list.item(i).data(Qt.ItemDataRole.UserRole)
            )
        
        self.accept()
    
    def get_character(self) -> Character:
        """获取角色"""
        return self.character


class CharacterManagerDialog(QDialog):
    """角色库管理主对话框"""
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.library = get_character_library()
        
        self.setWindowTitle("📚 角色库管理")
        self.resize(1000, 700)
        
        self.setup_ui()
        self.refresh_display()
    
    def setup_ui(self):
        """初始化UI"""
        layout = QVBoxLayout(self)
        
        # 顶部工具栏
        toolbar_layout = QHBoxLayout()
        
        # 搜索框
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("🔍 搜索角色名称或别名...")
        self.search_input.textChanged.connect(self.on_search)
        self.search_input.setFixedWidth(300)
        toolbar_layout.addWidget(self.search_input)
        
        toolbar_layout.addStretch()
        
        # 统计信息
        self.stats_label = QLabel()
        self.stats_label.setStyleSheet("font-size: 12px; color: #666;")
        toolbar_layout.addWidget(self.stats_label)
        
        toolbar_layout.addStretch()
        
        # 新增按钮
        add_btn = QPushButton("➕ 新增角色")
        add_btn.setStyleSheet("""
            QPushButton {
                background-color: #4caf50;
                color: white;
                border: none;
                border-radius: 6px;
                padding: 8px 16px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #45a049;
            }
        """)
        add_btn.clicked.connect(self.add_character)
        toolbar_layout.addWidget(add_btn)
        
        # 批量导入按钮（从文件夹导入）
        batch_import_btn = QPushButton("📁 批量导入")
        batch_import_btn.setStyleSheet("""
            QPushButton {
                background-color: #ff9800;
                color: white;
                border: none;
                border-radius: 6px;
                padding: 8px 16px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #f57c00;
            }
        """)
        batch_import_btn.setToolTip("从文件夹批量导入图片\n自动使用文件名作为角色名\n支持设置分类（类型/分类）")
        batch_import_btn.clicked.connect(self.batch_import_from_folder)
        toolbar_layout.addWidget(batch_import_btn)
        
        # 批量导出按钮（导出到文件夹或ZIP）
        batch_export_btn = QPushButton("📤 批量导出")
        batch_export_btn.setStyleSheet("""
            QPushButton {
                background-color: #4caf50;
                color: white;
                border: none;
                border-radius: 6px;
                padding: 8px 16px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #45a049;
            }
        """)
        batch_export_btn.setToolTip("导出角色库到文件夹或ZIP\n保持两层文件夹结构")
        batch_export_btn.clicked.connect(self.batch_export_library)
        toolbar_layout.addWidget(batch_export_btn)
        
        # 导入CSV（保留旧功能）
        import_btn = QPushButton("📥 导入CSV")
        import_btn.clicked.connect(self.import_csv)
        toolbar_layout.addWidget(import_btn)
        
        layout.addLayout(toolbar_layout)
        
        # 角色显示区域
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setStyleSheet("""
            QScrollArea {
                border: 1px solid #ddd;
                border-radius: 8px;
                background-color: #fafafa;
            }
        """)
        
        self.characters_container = QWidget()
        self.characters_layout = QGridLayout(self.characters_container)
        self.characters_layout.setSpacing(15)
        self.characters_layout.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        
        scroll_area.setWidget(self.characters_container)
        layout.addWidget(scroll_area, stretch=1)
        
        # 底部按钮
        bottom_layout = QHBoxLayout()
        bottom_layout.addStretch()
        
        close_btn = QPushButton("✅ 关闭")
        close_btn.setStyleSheet("""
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
        close_btn.clicked.connect(self.accept)
        bottom_layout.addWidget(close_btn)
        
        layout.addLayout(bottom_layout)
    
    def refresh_display(self, characters=None):
        """刷新显示"""
        # 清空现有显示
        while self.characters_layout.count():
            item = self.characters_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        
        # 获取要显示的角色
        if characters is None:
            characters = self.library.get_all_characters()
        
        # 排序（按使用次数降序）
        characters = sorted(characters, key=lambda c: c.usage_count, reverse=True)
        
        # 显示角色卡片
        if characters:
            row, col = 0, 0
            max_cols = 4  # 每行最多4个
            
            for char in characters:
                card = CharacterCard(char)
                card.edit_clicked.connect(self.edit_character)
                card.delete_clicked.connect(self.delete_character)
                
                self.characters_layout.addWidget(card, row, col)
                
                col += 1
                if col >= max_cols:
                    col = 0
                    row += 1
        else:
            # 空状态
            empty_label = QLabel("📭 暂无角色\n点击「新增角色」按钮开始添加")
            empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty_label.setStyleSheet("""
                font-size: 16px;
                color: #999;
                padding: 60px;
            """)
            self.characters_layout.addWidget(empty_label, 0, 0)
        
        # 更新统计信息
        stats = self.library.get_statistics()
        self.stats_label.setText(
            f"📊 共 {stats['total_characters']} 个角色 | "
            f"📸 {stats['total_images']} 张图片 | "
            f"🔥 总使用 {stats['total_usage']} 次"
        )
    
    def on_search(self, query):
        """搜索"""
        results = self.library.search_characters(query)
        self.refresh_display(results)
    
    def batch_import_from_folder(self):
        """从文件夹批量导入角色（新功能）"""
        from PyQt6.QtWidgets import QInputDialog
        
        # 选择文件夹
        folder_path = QFileDialog.getExistingDirectory(
            self,
            "选择图片文件夹",
            ""
        )
        
        if not folder_path:
            return
        
        # 询问分类信息
        category_type, ok1 = QInputDialog.getText(
            self,
            "设置分类",
            "第一层分类（类型）：\n例如：kpop, 山海经, 角色等\n留空表示'未分类'",
            QLineEdit.EchoMode.Normal,
            ""
        )
        
        if not ok1:
            return
        
        category_class, ok2 = QInputDialog.getText(
            self,
            "设置分类",
            "第二层分类（分类）：\n例如：人物, 道具, 场景等\n留空表示'未分类'",
            QLineEdit.EchoMode.Normal,
            ""
        )
        
        if not ok2:
            return
        
        # 执行批量导入
        try:
            success, fail, errors = self.library.batch_import_from_folder(
                folder_path,
                category_type=category_type.strip(),
                category_class=category_class.strip()
            )
            
            # 刷新显示
            self.refresh_display()
            
            # 显示结果
            if errors:
                error_msg = "\n".join(errors[:5])  # 只显示前5个错误
                if len(errors) > 5:
                    error_msg += f"\n... 还有 {len(errors)-5} 个错误"
                QMessageBox.information(
                    self,
                    "批量导入完成",
                    f"✅ 成功: {success} 个文件\n"
                    f"❌ 失败: {fail} 个文件\n\n"
                    f"错误详情：\n{error_msg}"
                )
            else:
                QMessageBox.information(
                    self,
                    "批量导入完成",
                    f"✅ 成功导入 {success} 个角色！\n\n"
                    f"类型: {category_type or '未分类'}\n"
                    f"分类: {category_class or '未分类'}\n\n"
                    f"图片已保存到:\ncharacter_library/{category_type or '未分类'}/{category_class or '未分类'}/"
                )
        
        except Exception as e:
            logging.error(f"批量导入失败: {e}", exc_info=True)
            QMessageBox.critical(self, "错误", f"批量导入失败：\n{str(e)}")
    
    def batch_export_library(self):
        """批量导出角色库"""
        from PyQt6.QtWidgets import QInputDialog
        
        # 询问导出方式
        items = ["📁 导出为文件夹", "📦 导出为ZIP压缩包"]
        item, ok = QInputDialog.getItem(
            self,
            "选择导出方式",
            "请选择导出格式：",
            items,
            0,
            False
        )
        
        if not ok:
            return
        
        is_zip = "ZIP" in item
        
        # 选择保存位置
        if is_zip:
            save_path, _ = QFileDialog.getSaveFileName(
                self,
                "保存ZIP文件",
                "character_library_export.zip",
                "ZIP文件 (*.zip)"
            )
        else:
            save_path = QFileDialog.getExistingDirectory(
                self,
                "选择导出目录",
                ""
            )
        
        if not save_path:
            return
        
        try:
            # 执行导出
            if is_zip:
                success = self.library.export_to_zip(save_path)
            else:
                success = self.library.export_to_folder(save_path)
            
            if success:
                QMessageBox.information(
                    self,
                    "导出成功",
                    f"✅ 角色库已成功导出到：\n{save_path}\n\n"
                    f"📊 导出了 {len(self.library.characters)} 个角色\n"
                    f"保持了两层文件夹结构（类型/分类）"
                )
            else:
                QMessageBox.warning(self, "导出失败", "导出失败，请查看日志文件！")
        
        except Exception as e:
            logging.error(f"导出失败: {e}", exc_info=True)
            QMessageBox.critical(self, "错误", f"导出失败：\n{str(e)}")
    
    def batch_import_characters(self):
        """批量导入角色（旧功能 - 保留）"""
        # 选择图片文件
        file_paths, _ = QFileDialog.getOpenFileNames(
            self,
            "批量导入角色图片",
            "",
            "图片文件 (*.png *.jpg *.jpeg *.bmp *.webp);;所有文件 (*.*)"
        )
        
        if not file_paths:
            return
        
        # 创建导入进度对话框
        from batch_match_dialog import BatchMatchDialog  # 复用进度对话框
        progress_dialog = BatchMatchDialog(len(file_paths), self)
        progress_dialog.setWindowTitle("📁 批量导入角色")
        progress_dialog.findChildren(QLabel)[0].setText("📊 批量导入进行中...")
        progress_dialog.show()
        QApplication.processEvents()
        
        # 统计
        success_count = 0
        skipped_count = 0
        failed_count = 0
        
        # 遍历导入
        for i, file_path in enumerate(file_paths):
            try:
                # 使用文件名作为角色名（去除扩展名）
                character_name = Path(file_path).stem
                
                # 检查是否已存在
                if self.library.get_character(character_name):
                    progress_dialog.update_progress(
                        i + 1,
                        skipped=True,
                        message=f"⏭️ 跳过: {character_name} (已存在)"
                    )
                    skipped_count += 1
                    QApplication.processEvents()
                    continue
                
                # 创建角色
                character = Character(
                    name=character_name,
                    image_paths=[file_path],
                    aliases=[],
                    tags=[],
                    usage_count=0
                )
                
                # 添加到库中
                if self.library.add_character(character):
                    progress_dialog.update_progress(
                        i + 1,
                        success=True,
                        message=f"✅ 成功: {character_name}"
                    )
                    success_count += 1
                else:
                    progress_dialog.update_progress(
                        i + 1,
                        failed=True,
                        message=f"❌ 失败: {character_name} (添加失败)"
                    )
                    failed_count += 1
                
            except Exception as e:
                logging.error(f"导入角色失败 {file_path}: {e}", exc_info=True)
                progress_dialog.update_progress(
                    i + 1,
                    failed=True,
                    message=f"❌ 错误: {Path(file_path).stem} - {str(e)[:30]}"
                )
                failed_count += 1
            
            QApplication.processEvents()
        
        # 刷新显示
        self.refresh_display()
        
        # 等待用户关闭
        progress_dialog.exec()
        
        # 显示结果摘要
        QMessageBox.information(
            self,
            "批量导入完成",
            f"📊 批量导入统计：\n\n"
            f"✅ 成功: {success_count} 个角色\n"
            f"⏭️ 跳过: {skipped_count} 个角色（已存在）\n"
            f"❌ 失败: {failed_count} 个角色\n\n"
            f"总计: {len(file_paths)} 个文件"
        )
    
    def add_character(self):
        """新增角色"""
        dialog = CharacterEditDialog(parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            character = dialog.get_character()
            if self.library.add_character(character):
                QMessageBox.information(self, "成功", f"角色「{character.name}」已添加！")
                self.refresh_display()
            else:
                QMessageBox.warning(self, "失败", "添加角色失败！可能是角色名已存在。")
    
    def edit_character(self, name: str):
        """编辑角色"""
        char = self.library.get_character(name)
        if not char:
            return
        
        dialog = CharacterEditDialog(char, parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            updated_char = dialog.get_character()
            if self.library.update_character(name, updated_char):
                QMessageBox.information(self, "成功", f"角色「{updated_char.name}」已更新！")
                self.refresh_display()
            else:
                QMessageBox.warning(self, "失败", "更新角色失败！")
    
    def delete_character(self, name: str):
        """删除角色"""
        reply = QMessageBox.question(
            self,
            "确认删除",
            f"确定要删除角色「{name}」吗？\n\n此操作不可恢复！",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        
        if reply == QMessageBox.StandardButton.Yes:
            if self.library.delete_character(name):
                QMessageBox.information(self, "成功", f"角色「{name}」已删除！")
                self.refresh_display()
            else:
                QMessageBox.warning(self, "失败", "删除角色失败！")
    
    def import_csv(self):
        """导入CSV"""
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "选择CSV文件",
            "",
            "CSV文件 (*.csv);;所有文件 (*.*)"
        )
        
        if file_path:
            if self.library.import_from_csv(file_path):
                QMessageBox.information(self, "成功", "CSV导入成功！")
                self.refresh_display()
            else:
                QMessageBox.warning(self, "失败", "CSV导入失败！")
    
    def export_csv(self):
        """导出CSV"""
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "保存CSV文件",
            "character_library.csv",
            "CSV文件 (*.csv);;所有文件 (*.*)"
        )
        
        if file_path:
            if self.library.export_to_csv(file_path):
                QMessageBox.information(self, "成功", f"已导出到:\n{file_path}")
            else:
                QMessageBox.warning(self, "失败", "导出失败！")


if __name__ == "__main__":
    # 测试代码
    import sys
    from PyQt6.QtWidgets import QApplication
    
    app = QApplication(sys.argv)
    
    dialog = CharacterManagerDialog()
    dialog.exec()
    
    sys.exit(app.exec())

