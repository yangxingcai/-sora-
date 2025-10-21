"""
匹配结果确认对话框
显示智能匹配的结果并让用户确认
"""

import logging
from pathlib import Path
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, 
                            QPushButton, QGroupBox, QGridLayout,
                            QMessageBox, QWidget, QScrollArea, QFrame,
                            QCheckBox)
from PyQt6.QtCore import Qt, pyqtSignal, QSize
from PyQt6.QtGui import QPixmap, QImage
from thumbnail_widgets import ThumbnailLabel


class MatchResultCard(QFrame):
    """匹配结果卡片"""
    
    def __init__(self, character, score, match_type, selected=True, parent=None):
        super().__init__(parent)
        self.character = character
        self.score = score
        self.match_type = match_type
        self.selected = selected
        
        self.setFrameStyle(QFrame.Shape.Box)
        self.setStyleSheet("""
            MatchResultCard {
                border: 2px solid #4caf50;
                border-radius: 8px;
                background-color: #f1f8e9;
                padding: 10px;
            }
            MatchResultCard:hover {
                border-color: #388e3c;
                background-color: #e8f5e9;
            }
        """)
        
        layout = QVBoxLayout(self)
        layout.setSpacing(8)
        
        # 顶部：复选框 + 角色名 + 匹配分数
        top_layout = QHBoxLayout()
        
        self.checkbox = QCheckBox()
        self.checkbox.setChecked(selected)
        self.checkbox.setStyleSheet("font-size: 14px;")
        top_layout.addWidget(self.checkbox)
        
        name_label = QLabel(f"<b>{character.name}</b>")
        name_label.setStyleSheet("font-size: 14px; color: #2e7d32;")
        top_layout.addWidget(name_label)
        
        top_layout.addStretch()
        
        # 匹配类型标签
        match_badge = QLabel(match_type)
        if "精确" in match_type:
            badge_style = "background-color: #4caf50; color: white;"
        elif "别名" in match_type:
            badge_style = "background-color: #2196f3; color: white;"
        else:
            badge_style = "background-color: #ff9800; color: white;"
        
        match_badge.setStyleSheet(f"""
            {badge_style}
            padding: 4px 8px;
            border-radius: 4px;
            font-size: 11px;
            font-weight: bold;
        """)
        top_layout.addWidget(match_badge)
        
        # 分数标签
        score_label = QLabel(f"{score}分")
        score_label.setStyleSheet("""
            background-color: #fff;
            color: #4caf50;
            padding: 4px 8px;
            border-radius: 4px;
            font-size: 11px;
            font-weight: bold;
            border: 1px solid #4caf50;
        """)
        top_layout.addWidget(score_label)
        
        layout.addLayout(top_layout)
        
        # 中部：角色信息
        info_layout = QHBoxLayout()
        
        # 左侧：第一张参考图缩略图
        if character.image_paths:
            thumbnail = ThumbnailLabel(character.image_paths[0], size=(100, 100))
            info_layout.addWidget(thumbnail)
        else:
            placeholder = QLabel("📷\n无图片")
            placeholder.setFixedSize(100, 100)
            placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
            placeholder.setStyleSheet("""
                border: 2px dashed #ccc;
                border-radius: 4px;
                background-color: #fafafa;
                color: #999;
                font-size: 12px;
            """)
            info_layout.addWidget(placeholder)
        
        # 右侧：详细信息
        details_layout = QVBoxLayout()
        
        # 图片数量
        img_count = len(character.image_paths)
        img_label = QLabel(f"📸 {img_count} 张参考图")
        img_label.setStyleSheet("font-size: 12px; color: #666;")
        details_layout.addWidget(img_label)
        
        # 别名
        if character.aliases:
            alias_text = "、".join(character.aliases[:3])
            if len(character.aliases) > 3:
                alias_text += "..."
            alias_label = QLabel(f"别名: {alias_text}")
            alias_label.setStyleSheet("font-size: 11px; color: #888;")
            alias_label.setWordWrap(True)
            details_layout.addWidget(alias_label)
        
        # 标签
        if character.tags:
            tag_text = "、".join(character.tags[:3])
            if len(character.tags) > 3:
                tag_text += "..."
            tag_label = QLabel(f"🏷️ {tag_text}")
            tag_label.setStyleSheet("font-size: 11px; color: #888;")
            tag_label.setWordWrap(True)
            details_layout.addWidget(tag_label)
        
        # 使用统计
        usage_label = QLabel(f"📊 已使用 {character.usage_count} 次")
        usage_label.setStyleSheet("font-size: 11px; color: #888;")
        details_layout.addWidget(usage_label)
        
        details_layout.addStretch()
        
        info_layout.addLayout(details_layout, stretch=1)
        layout.addLayout(info_layout)
    
    def is_selected(self):
        """是否被选中"""
        return self.checkbox.isChecked()


class MatchResultDialog(QDialog):
    """匹配结果确认对话框"""
    
    def __init__(self, matches, prompt_text, parent=None):
        """
        初始化对话框
        
        Args:
            matches: [(Character对象, 匹配分数, 匹配类型), ...]
            prompt_text: 原始提示词文本
            parent: 父窗口
        """
        super().__init__(parent)
        self.matches = matches
        self.prompt_text = prompt_text
        self.result_cards = []
        
        self.setWindowTitle("🔍 智能匹配结果")
        self.resize(700, 600)
        
        self.setup_ui()
    
    def setup_ui(self):
        """初始化UI"""
        layout = QVBoxLayout(self)
        
        # 标题
        title_label = QLabel("✅ 找到以下匹配的角色")
        title_label.setStyleSheet("""
            font-size: 18px;
            font-weight: bold;
            color: #2e7d32;
            padding: 10px;
        """)
        layout.addWidget(title_label)
        
        # 提示词显示
        prompt_group = QGroupBox("📝 原始提示词")
        prompt_group.setStyleSheet("""
            QGroupBox {
                font-size: 13px;
                font-weight: bold;
                border: 2px solid #e0e0e0;
                border-radius: 6px;
                margin-top: 12px;
                padding-top: 15px;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 15px;
                padding: 0 5px;
            }
        """)
        prompt_layout = QVBoxLayout(prompt_group)
        
        prompt_display = QLabel(self.prompt_text)
        prompt_display.setWordWrap(True)
        prompt_display.setStyleSheet("""
            background-color: #f5f5f5;
            padding: 10px;
            border-radius: 4px;
            font-size: 12px;
            color: #333;
        """)
        prompt_layout.addWidget(prompt_display)
        
        layout.addWidget(prompt_group)
        
        # 说明文字
        info_label = QLabel(
            "💡 已自动选中所有匹配的角色，您可以取消不需要的角色，然后点击「确认应用」"
        )
        info_label.setStyleSheet("""
            font-size: 12px;
            color: #666;
            background-color: #e3f2fd;
            padding: 10px;
            border-radius: 4px;
            border-left: 4px solid #2196f3;
        """)
        info_label.setWordWrap(True)
        layout.addWidget(info_label)
        
        # 匹配结果显示区域
        results_group = QGroupBox(f"匹配结果（共 {len(self.matches)} 个）")
        results_group.setStyleSheet("""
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
        results_layout = QVBoxLayout(results_group)
        
        # 滚动区域
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll_area.setStyleSheet("""
            QScrollArea {
                border: none;
                background-color: #fafafa;
            }
        """)
        
        cards_container = QWidget()
        cards_layout = QVBoxLayout(cards_container)
        cards_layout.setSpacing(10)
        cards_layout.setContentsMargins(5, 5, 5, 5)
        
        # 创建结果卡片
        for character, score, match_type in self.matches:
            card = MatchResultCard(character, score, match_type, selected=True)
            self.result_cards.append(card)
            cards_layout.addWidget(card)
        
        cards_layout.addStretch()
        
        scroll_area.setWidget(cards_container)
        results_layout.addWidget(scroll_area)
        
        layout.addWidget(results_group, stretch=1)
        
        # 底部按钮
        buttons_layout = QHBoxLayout()
        
        # 全选/全不选
        select_all_btn = QPushButton("✅ 全选")
        select_all_btn.setStyleSheet("""
            QPushButton {
                background-color: #2196f3;
                color: white;
                border: none;
                border-radius: 4px;
                padding: 8px 16px;
                font-size: 13px;
            }
            QPushButton:hover {
                background-color: #1976d2;
            }
        """)
        select_all_btn.clicked.connect(self.select_all)
        buttons_layout.addWidget(select_all_btn)
        
        deselect_all_btn = QPushButton("❌ 全不选")
        deselect_all_btn.setStyleSheet("""
            QPushButton {
                background-color: #757575;
                color: white;
                border: none;
                border-radius: 4px;
                padding: 8px 16px;
                font-size: 13px;
            }
            QPushButton:hover {
                background-color: #616161;
            }
        """)
        deselect_all_btn.clicked.connect(self.deselect_all)
        buttons_layout.addWidget(deselect_all_btn)
        
        buttons_layout.addStretch()
        
        # 确认按钮
        confirm_btn = QPushButton("✅ 确认应用")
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
    
    def select_all(self):
        """全选"""
        for card in self.result_cards:
            card.checkbox.setChecked(True)
    
    def deselect_all(self):
        """全不选"""
        for card in self.result_cards:
            card.checkbox.setChecked(False)
    
    def get_selected_characters(self):
        """获取选中的角色列表"""
        selected = []
        for card in self.result_cards:
            if card.is_selected():
                selected.append(card.character)
        return selected
    
    def get_selected_image_paths(self):
        """获取选中角色的参考图路径（最多3张）"""
        image_paths = []
        
        for card in self.result_cards:
            if card.is_selected():
                # 每个角色取第一张图片
                if card.character.image_paths:
                    image_paths.append(card.character.image_paths[0])
                
                # 限制最多3张
                if len(image_paths) >= 3:
                    break
        
        return image_paths


if __name__ == "__main__":
    # 测试代码
    import sys
    from PyQt6.QtWidgets import QApplication
    from character_library import Character
    
    app = QApplication(sys.argv)
    
    # 创建测试数据
    char1 = Character(
        name="rumikid",
        image_paths=["images/test1.png", "images/test2.png"],
        aliases=["rumi", "kid"],
        tags=["主角", "男性"],
        usage_count=5
    )
    
    char2 = Character(
        name="jinu",
        image_paths=["images/jinu.png"],
        aliases=["jin"],
        tags=["主角", "女性"],
        usage_count=3
    )
    
    matches = [
        (char1, 100, "精确匹配"),
        (char2, 90, "别名匹配")
    ]
    
    dialog = MatchResultDialog(
        matches,
        "rumikid&jinu in the forest",
        None
    )
    
    result = dialog.exec()
    
    if result == QDialog.DialogCode.Accepted:
        selected = dialog.get_selected_characters()
        print(f"选中了 {len(selected)} 个角色:")
        for char in selected:
            print(f"  - {char.name}")
        
        image_paths = dialog.get_selected_image_paths()
        print(f"\n参考图路径: {image_paths}")
    
    sys.exit(app.exec())

