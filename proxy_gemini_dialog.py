# -*- coding: utf-8 -*-
"""
中转API配置对话框
用于配置和管理中转站API调用Gemini Pro
"""

import sys
import json
import logging
from pathlib import Path
from typing import Dict, List, Optional
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, 
                            QPushButton, QLineEdit, QComboBox, QTextEdit,
                            QGroupBox, QGridLayout, QMessageBox, QTableWidget,
                            QTableWidgetItem, QHeaderView, QCheckBox,
                            QSplitter, QFrame, QScrollArea, QWidget)
from PyQt6.QtCore import Qt, pyqtSignal, QTimer
from PyQt6.QtGui import QFont, QColor

from proxy_gemini_api import proxy_gemini_manager, ProxyGeminiAPI


class ProxyAPIConfigDialog(QDialog):
    """中转API配置对话框"""
    
    config_updated = pyqtSignal()  # 配置更新信号
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("中转API配置 - Gemini Pro")
        self.resize(800, 600)
        self.setMinimumSize(700, 500)
        
        # 数据
        self.config_file = Path("proxy_gemini_config.json")
        self.config_data = self.load_config()
        
        # 初始化UI
        self.init_ui()
        self.load_existing_configs()
        
    def init_ui(self):
        """初始化用户界面"""
        layout = QVBoxLayout(self)
        layout.setSpacing(20)
        layout.setContentsMargins(20, 20, 20, 20)
        
        # 标题
        title_label = QLabel("🚀 中转API配置 - Gemini Pro")
        title_label.setFont(QFont("Microsoft YaHei", 16, QFont.Weight.Bold))
        title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_label.setStyleSheet("color: #1976d2; margin-bottom: 10px;")
        layout.addWidget(title_label)
        
        # 说明文本
        info_label = QLabel("通过中转站API调用Google Gemini Pro，突破免费账号限制")
        info_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        info_label.setStyleSheet("color: #666; margin-bottom: 20px;")
        layout.addWidget(info_label)
        
        # 创建分割器
        splitter = QSplitter(Qt.Orientation.Horizontal)
        layout.addWidget(splitter)
        
        # 左侧：添加/编辑配置
        left_widget = self.create_config_panel()
        splitter.addWidget(left_widget)
        
        # 右侧：现有配置列表
        right_widget = self.create_config_list()
        splitter.addWidget(right_widget)
        
        # 设置分割器比例
        splitter.setSizes([400, 400])
        
        # 底部按钮
        button_layout = QHBoxLayout()
        button_layout.addStretch()
        
        self.test_button = QPushButton("🧪 测试连接")
        self.test_button.clicked.connect(self.test_connection)
        self.test_button.setStyleSheet("""
            QPushButton {
                background-color: #4caf50;
                color: white;
                border: none;
                padding: 8px 16px;
                border-radius: 4px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #45a049;
            }
        """)
        button_layout.addWidget(self.test_button)
        
        self.save_button = QPushButton("💾 保存配置")
        self.save_button.clicked.connect(lambda: self.save_config(show_message=True))
        self.save_button.setStyleSheet("""
            QPushButton {
                background-color: #2196f3;
                color: white;
                border: none;
                padding: 8px 16px;
                border-radius: 4px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #1976d2;
            }
        """)
        button_layout.addWidget(self.save_button)
        
        self.close_button = QPushButton("❌ 关闭")
        self.close_button.clicked.connect(self.accept)
        self.close_button.setStyleSheet("""
            QPushButton {
                background-color: #f44336;
                color: white;
                border: none;
                padding: 8px 16px;
                border-radius: 4px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #da190b;
            }
        """)
        button_layout.addWidget(self.close_button)
        
        layout.addLayout(button_layout)
    
    def create_config_panel(self):
        """创建配置面板"""
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setSpacing(15)
        
        # 配置组
        config_group = QGroupBox("📝 添加/编辑配置")
        config_group.setStyleSheet("""
            QGroupBox {
                font-weight: bold;
                border: 2px solid #ddd;
                border-radius: 8px;
                margin-top: 10px;
                padding-top: 10px;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 5px 0 5px;
            }
        """)
        config_layout = QGridLayout(config_group)
        config_layout.setSpacing(10)
        
        # 配置名称
        config_layout.addWidget(QLabel("配置名称:"), 0, 0)
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("例如：中转站1")
        config_layout.addWidget(self.name_edit, 0, 1)
        
        # API密钥
        config_layout.addWidget(QLabel("API密钥:"), 1, 0)
        self.api_key_edit = QLineEdit()
        self.api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key_edit.setPlaceholderText("输入中转站API密钥")
        config_layout.addWidget(self.api_key_edit, 1, 1)
        
        # 显示密钥按钮
        self.show_key_checkbox = QCheckBox("显示")
        self.show_key_checkbox.stateChanged.connect(self.toggle_api_key_visibility)
        config_layout.addWidget(self.show_key_checkbox, 1, 2)
        
        # 端点地址
        config_layout.addWidget(QLabel("端点地址:"), 2, 0)
        self.endpoint_edit = QLineEdit()
        self.endpoint_edit.setPlaceholderText("https://your-proxy-api.com")
        config_layout.addWidget(self.endpoint_edit, 2, 1)
        
        # 模型输入
        config_layout.addWidget(QLabel("模型名称:"), 3, 0)
        self.model_edit = QLineEdit()
        self.model_edit.setPlaceholderText("例如：[渠道3]cli鹿鹿的gemini-2.5-pro")
        self.model_edit.setText("[渠道3]cli鹿鹿的gemini-2.5-pro")  # 默认值
        config_layout.addWidget(self.model_edit, 3, 1)
        
        # 温度设置
        config_layout.addWidget(QLabel("温度:"), 4, 0)
        self.temperature_edit = QLineEdit("0.4")
        self.temperature_edit.setPlaceholderText("0.0-1.0")
        config_layout.addWidget(self.temperature_edit, 4, 1)
        
        # 最大Token数
        config_layout.addWidget(QLabel("最大Token:"), 5, 0)
        self.max_tokens_edit = QLineEdit("2048")
        self.max_tokens_edit.setPlaceholderText("最大生成token数")
        config_layout.addWidget(self.max_tokens_edit, 5, 1)
        
        layout.addWidget(config_group)
        
        # 操作按钮
        button_layout = QHBoxLayout()
        
        self.add_button = QPushButton("➕ 添加配置")
        self.add_button.clicked.connect(self.add_config)
        self.add_button.setStyleSheet("""
            QPushButton {
                background-color: #4caf50;
                color: white;
                border: none;
                padding: 8px 16px;
                border-radius: 4px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #45a049;
            }
        """)
        button_layout.addWidget(self.add_button)
        
        self.update_button = QPushButton("✏️ 更新配置")
        self.update_button.clicked.connect(self.update_config)
        self.update_button.setEnabled(False)
        self.update_button.setStyleSheet("""
            QPushButton {
                background-color: #ff9800;
                color: white;
                border: none;
                padding: 8px 16px;
                border-radius: 4px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #f57c00;
            }
            QPushButton:disabled {
                background-color: #ccc;
            }
        """)
        button_layout.addWidget(self.update_button)
        
        self.clear_button = QPushButton("🗑️ 清空")
        self.clear_button.clicked.connect(self.clear_form)
        self.clear_button.setStyleSheet("""
            QPushButton {
                background-color: #9e9e9e;
                color: white;
                border: none;
                padding: 8px 16px;
                border-radius: 4px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #757575;
            }
        """)
        button_layout.addWidget(self.clear_button)
        
        layout.addLayout(button_layout)
        layout.addStretch()
        
        return widget
    
    def create_config_list(self):
        """创建配置列表"""
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setSpacing(15)
        
        # 配置列表组
        list_group = QGroupBox("📋 现有配置")
        list_group.setStyleSheet("""
            QGroupBox {
                font-weight: bold;
                border: 2px solid #ddd;
                border-radius: 8px;
                margin-top: 10px;
                padding-top: 10px;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 5px 0 5px;
            }
        """)
        list_layout = QVBoxLayout(list_group)
        
        # 配置表格
        self.config_table = QTableWidget()
        self.config_table.setColumnCount(5)
        self.config_table.setHorizontalHeaderLabels([
            "名称", "端点", "模型", "状态", "操作"
        ])
        
        # 设置表格属性
        self.config_table.horizontalHeader().setStretchLastSection(True)
        self.config_table.setAlternatingRowColors(True)
        self.config_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.config_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        
        # 设置列宽
        header = self.config_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        
        list_layout.addWidget(self.config_table)
        
        # 列表操作按钮
        list_button_layout = QHBoxLayout()
        
        self.edit_button = QPushButton("✏️ 编辑")
        self.edit_button.clicked.connect(self.edit_config)
        self.edit_button.setEnabled(False)
        list_button_layout.addWidget(self.edit_button)
        
        self.delete_button = QPushButton("🗑️ 删除")
        self.delete_button.clicked.connect(self.delete_config)
        self.delete_button.setEnabled(False)
        list_button_layout.addWidget(self.delete_button)
        
        self.set_current_button = QPushButton("⭐ 设为当前")
        self.set_current_button.clicked.connect(self.set_current_config)
        self.set_current_button.setEnabled(False)
        list_button_layout.addWidget(self.set_current_button)
        
        list_button_layout.addStretch()
        list_layout.addLayout(list_button_layout)
        
        layout.addWidget(list_group)
        
        # 连接表格选择事件
        self.config_table.selectionModel().selectionChanged.connect(self.on_selection_changed)
        
        return widget
    
    def toggle_api_key_visibility(self):
        """切换API密钥显示/隐藏"""
        if self.show_key_checkbox.isChecked():
            self.api_key_edit.setEchoMode(QLineEdit.EchoMode.Normal)
        else:
            self.api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
    
    def load_config(self) -> Dict:
        """加载配置文件"""
        if self.config_file.exists():
            try:
                with open(self.config_file, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except Exception as e:
                logging.error(f"加载配置文件失败: {e}")
        return {"configs": {}, "current": None}
    
    def save_config(self, show_message=False):
        """保存配置到文件"""
        try:
            with open(self.config_file, 'w', encoding='utf-8') as f:
                json.dump(self.config_data, f, indent=2, ensure_ascii=False)
            logging.info("配置已保存")
            if show_message:
                QMessageBox.information(self, "成功", "配置已保存！")
            self.config_updated.emit()
        except Exception as e:
            logging.error(f"保存配置失败: {e}")
            QMessageBox.critical(self, "错误", f"保存配置失败: {e}")
    
    def load_existing_configs(self):
        """加载现有配置到表格"""
        self.config_table.setRowCount(0)
        
        for name, config in self.config_data.get("configs", {}).items():
            self.add_config_to_table(name, config)
    
    def add_config_to_table(self, name: str, config: Dict):
        """添加配置到表格"""
        row = self.config_table.rowCount()
        self.config_table.insertRow(row)
        
        # 名称
        self.config_table.setItem(row, 0, QTableWidgetItem(name))
        
        # 端点
        self.config_table.setItem(row, 1, QTableWidgetItem(config.get("endpoint", "")))
        
        # 模型
        self.config_table.setItem(row, 2, QTableWidgetItem(config.get("model", "gemini-2.5-pro")))
        
        # 状态
        status_item = QTableWidgetItem("未测试")
        status_item.setForeground(QColor("#ff9800"))
        self.config_table.setItem(row, 3, status_item)
        
        # 操作按钮
        test_btn = QPushButton("测试")
        test_btn.clicked.connect(lambda: self.test_single_config(name))
        self.config_table.setCellWidget(row, 4, test_btn)
    
    def add_config(self):
        """添加新配置并直接保存"""
        name = self.name_edit.text().strip()
        api_key = self.api_key_edit.text().strip()
        endpoint = self.endpoint_edit.text().strip()
        model = self.model_edit.text().strip()  # 使用手动输入的模型名称
        temperature = self.temperature_edit.text().strip()
        max_tokens = self.max_tokens_edit.text().strip()
        
        if not all([name, api_key, endpoint, model]):
            QMessageBox.warning(self, "警告", "请填写所有必填字段！")
            return
        
        try:
            temperature = float(temperature) if temperature else 0.4
            max_tokens = int(max_tokens) if max_tokens else 2048
        except ValueError:
            QMessageBox.warning(self, "警告", "温度和最大Token必须是数字！")
            return
        
        # 先测试连接
        try:
            test_client = ProxyGeminiAPI(api_key, endpoint, model)
            success, message = test_client.test_connection()
            if not success:
                QMessageBox.warning(self, "连接测试失败", f"无法连接到API：{message}")
                return
        except Exception as e:
            QMessageBox.warning(self, "连接测试失败", f"连接测试异常：{str(e)}")
            return
        
        # 保存到配置
        self.config_data.setdefault("configs", {})[name] = {
            "api_key": api_key,
            "endpoint": endpoint,
            "model": model,
            "temperature": temperature,
            "max_tokens": max_tokens
        }
        
        # 设置为当前配置
        self.config_data["current"] = name
        
        # 保存到文件
        self.save_config()
        
        # 更新proxy_gemini_manager的状态
        proxy_gemini_manager.add_api_client(name, api_key, endpoint, model)
        proxy_gemini_manager.set_current_client(name)
        
        # 添加到表格
        self.add_config_to_table(name, self.config_data["configs"][name])
        
        # 清空表单
        self.clear_form()
        
        QMessageBox.information(self, "成功", f"配置 '{name}' 已保存并设为当前使用！")
    
    def update_config(self):
        """更新配置"""
        current_row = self.config_table.currentRow()
        if current_row < 0:
            QMessageBox.warning(self, "警告", "请先选择要更新的配置！")
            return
        
        old_name = self.config_table.item(current_row, 0).text()
        new_name = self.name_edit.text().strip()
        api_key = self.api_key_edit.text().strip()
        endpoint = self.endpoint_edit.text().strip()
        model = self.model_edit.text().strip()
        temperature = self.temperature_edit.text().strip()
        max_tokens = self.max_tokens_edit.text().strip()
        
        if not all([new_name, api_key, endpoint, model]):
            QMessageBox.warning(self, "警告", "请填写所有必填字段！")
            return
        
        try:
            temperature = float(temperature) if temperature else 0.4
            max_tokens = int(max_tokens) if max_tokens else 2048
        except ValueError:
            QMessageBox.warning(self, "警告", "温度和最大Token必须是数字！")
            return
        
        # 先测试连接
        try:
            test_client = ProxyGeminiAPI(api_key, endpoint, model)
            success, message = test_client.test_connection()
            if not success:
                QMessageBox.warning(self, "连接测试失败", f"无法连接到API：{message}")
                return
        except Exception as e:
            QMessageBox.warning(self, "连接测试失败", f"连接测试异常：{str(e)}")
            return
        
        # 如果名称改变了，检查新名称是否已存在
        if old_name != new_name and new_name in self.config_data.get("configs", {}):
            QMessageBox.warning(self, "警告", "新配置名称已存在！")
            return
        
        # 删除旧配置
        if old_name in self.config_data.get("configs", {}):
            del self.config_data["configs"][old_name]
        
        # 添加新配置
        self.config_data.setdefault("configs", {})[new_name] = {
            "api_key": api_key,
            "endpoint": endpoint,
            "model": model,
            "temperature": temperature,
            "max_tokens": max_tokens
        }
        
        # 如果当前配置被更新，更新当前配置名称
        if self.config_data.get("current") == old_name:
            self.config_data["current"] = new_name
        
        # 保存到文件
        self.save_config()
        
        # 重新加载表格
        self.load_existing_configs()
        
        # 清空表单
        self.clear_form()
        
        QMessageBox.information(self, "成功", f"配置已更新为 '{new_name}'！")
    
    def delete_config(self):
        """删除配置"""
        current_row = self.config_table.currentRow()
        if current_row < 0:
            return
        
        name = self.config_table.item(current_row, 0).text()
        
        reply = QMessageBox.question(
            self, "确认删除", 
            f"确定要删除配置 '{name}' 吗？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        
        if reply == QMessageBox.StandardButton.Yes:
            # 从管理器移除
            proxy_gemini_manager.remove_api_client(name)
            
            # 从配置中移除
            if name in self.config_data.get("configs", {}):
                del self.config_data["configs"][name]
            
            # 从表格移除
            self.config_table.removeRow(current_row)
            
            QMessageBox.information(self, "成功", f"配置 '{name}' 已删除！")
    
    def edit_config(self):
        """编辑配置"""
        current_row = self.config_table.currentRow()
        if current_row < 0:
            return
        
        name = self.config_table.item(current_row, 0).text()
        config = self.config_data.get("configs", {}).get(name, {})
        
        # 填充表单
        self.name_edit.setText(name)
        self.api_key_edit.setText(config.get("api_key", ""))
        self.endpoint_edit.setText(config.get("endpoint", ""))
        self.model_edit.setText(config.get("model", "[渠道3]cli鹿鹿的gemini-2.5-pro"))
        self.temperature_edit.setText(str(config.get("temperature", 0.4)))
        self.max_tokens_edit.setText(str(config.get("max_tokens", 2048)))
        
        # 启用更新按钮
        self.update_button.setEnabled(True)
        self.add_button.setEnabled(False)
    
    def set_current_config(self):
        """设置当前配置"""
        current_row = self.config_table.currentRow()
        if current_row < 0:
            QMessageBox.warning(self, "提示", "请先选择一个配置！")
            return
        
        name = self.config_table.item(current_row, 0).text()
        
        # 检查配置是否存在
        if name not in self.config_data.get("configs", {}):
            QMessageBox.critical(self, "错误", f"配置 '{name}' 不存在！")
            return
        
        # 获取配置信息
        config = self.config_data["configs"][name]
        
        try:
            # 直接创建客户端，不进行连接验证
            from proxy_gemini_api import ProxyGeminiAPI
            client = ProxyGeminiAPI(
                config["api_key"], 
                config["endpoint"], 
                config["model"]
            )
            
            # 直接添加到管理器
            proxy_gemini_manager.api_clients[name] = client
            proxy_gemini_manager.current_client = client
            
            # 更新配置
            self.config_data["current"] = name
            self.save_config()
            
            QMessageBox.information(self, "成功", f"已设置 '{name}' 为当前配置！\n\n注意：未进行连接验证，使用时将自动测试连接。")
                
        except Exception as e:
            logging.error(f"设置当前配置失败: {e}", exc_info=True)
            QMessageBox.critical(self, "错误", f"设置当前配置失败：\n{str(e)}")
    
    def test_single_config(self, name: str):
        """测试单个配置"""
        config = self.config_data.get("configs", {}).get(name, {})
        if not config:
            return
        
        try:
            # 创建临时客户端进行测试
            client = ProxyGeminiAPI(
                config["api_key"],
                config["endpoint"],
                config["model"]
            )
            
            if client.test_connection():
                # 更新状态
                for row in range(self.config_table.rowCount()):
                    if self.config_table.item(row, 0).text() == name:
                        status_item = QTableWidgetItem("✅ 正常")
                        status_item.setForeground(QColor("#4caf50"))
                        self.config_table.setItem(row, 3, status_item)
                        break
                QMessageBox.information(self, "测试成功", f"配置 '{name}' 连接正常！")
            else:
                QMessageBox.warning(self, "测试失败", f"配置 '{name}' 连接失败！")
        except Exception as e:
            QMessageBox.critical(self, "测试错误", f"测试配置 '{name}' 时出错: {e}")
    
    def test_connection(self):
        """测试当前表单中的配置连接"""
        name = self.name_edit.text().strip()
        api_key = self.api_key_edit.text().strip()
        endpoint = self.endpoint_edit.text().strip()
        model = self.model_edit.text().strip()
        
        if not all([name, api_key, endpoint, model]):
            QMessageBox.warning(self, "警告", "请填写所有必填字段！")
            return
        
        try:
            test_client = ProxyGeminiAPI(api_key, endpoint, model)
            success, message = test_client.test_connection()
            if success:
                QMessageBox.information(self, "测试成功", f"连接测试成功！\n{message}")
            else:
                QMessageBox.warning(self, "测试失败", f"连接测试失败：{message}")
        except Exception as e:
            QMessageBox.critical(self, "测试错误", f"测试连接时出错: {e}")
    
    def clear_form(self):
        """清空表单"""
        self.name_edit.clear()
        self.api_key_edit.clear()
        self.endpoint_edit.clear()
        self.model_edit.clear()
        self.model_edit.setText("[渠道3]cli鹿鹿的gemini-2.5-pro")  # 重置默认值
        self.temperature_edit.setText("0.4")
        self.max_tokens_edit.setText("2048")
        self.show_key_checkbox.setChecked(False)
        self.api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        
        self.update_button.setEnabled(False)
        self.add_button.setEnabled(True)
    
    def on_selection_changed(self):
        """选择改变时的处理"""
        has_selection = self.config_table.currentRow() >= 0
        self.edit_button.setEnabled(has_selection)
        self.delete_button.setEnabled(has_selection)
        self.set_current_button.setEnabled(has_selection)
