"""
批量匹配进度对话框
显示批量自动匹配的进度和结果
"""

import logging
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, 
                            QPushButton, QProgressBar, QTextEdit,
                            QMessageBox)
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QFont


class BatchMatchDialog(QDialog):
    """批量匹配进度对话框"""
    
    def __init__(self, total_count, parent=None):
        super().__init__(parent)
        self.total_count = total_count
        self.current_count = 0
        self.success_count = 0
        self.failed_count = 0
        self.skipped_count = 0
        self.cancelled = False
        
        self.setWindowTitle("🔍 批量自动匹配")
        self.setModal(True)
        self.resize(600, 450)
        
        self.setup_ui()
    
    def setup_ui(self):
        """初始化UI"""
        layout = QVBoxLayout(self)
        
        # 标题
        title_label = QLabel("📊 批量自动匹配进行中...")
        title_label.setStyleSheet("""
            font-size: 18px;
            font-weight: bold;
            color: #ff9800;
            padding: 10px;
        """)
        layout.addWidget(title_label)
        
        # 进度信息
        info_layout = QHBoxLayout()
        
        self.info_label = QLabel(f"正在处理: 0 / {self.total_count}")
        self.info_label.setStyleSheet("font-size: 14px; color: #333;")
        info_layout.addWidget(self.info_label)
        
        info_layout.addStretch()
        
        self.percentage_label = QLabel("0%")
        self.percentage_label.setStyleSheet("""
            font-size: 16px;
            font-weight: bold;
            color: #ff9800;
        """)
        info_layout.addWidget(self.percentage_label)
        
        layout.addLayout(info_layout)
        
        # 进度条
        self.progress_bar = QProgressBar()
        self.progress_bar.setMaximum(self.total_count)
        self.progress_bar.setValue(0)
        self.progress_bar.setStyleSheet("""
            QProgressBar {
                border: 2px solid #ddd;
                border-radius: 5px;
                text-align: center;
                height: 25px;
            }
            QProgressBar::chunk {
                background-color: #ff9800;
                border-radius: 3px;
            }
        """)
        layout.addWidget(self.progress_bar)
        
        # 统计信息
        stats_layout = QHBoxLayout()
        
        self.success_label = QLabel("✅ 成功: 0")
        self.success_label.setStyleSheet("color: #4caf50; font-weight: bold;")
        stats_layout.addWidget(self.success_label)
        
        self.failed_label = QLabel("❌ 失败: 0")
        self.failed_label.setStyleSheet("color: #f44336; font-weight: bold;")
        stats_layout.addWidget(self.failed_label)
        
        self.skipped_label = QLabel("⏭️ 跳过: 0")
        self.skipped_label.setStyleSheet("color: #9e9e9e; font-weight: bold;")
        stats_layout.addWidget(self.skipped_label)
        
        stats_layout.addStretch()
        
        layout.addLayout(stats_layout)
        
        # 详细日志
        log_label = QLabel("📝 详细日志：")
        log_label.setStyleSheet("font-weight: bold; color: #666; margin-top: 10px;")
        layout.addWidget(log_label)
        
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setStyleSheet("""
            QTextEdit {
                background-color: #f5f5f5;
                border: 1px solid #ddd;
                border-radius: 4px;
                padding: 8px;
                font-family: 'Consolas', 'Monaco', monospace;
                font-size: 11px;
            }
        """)
        layout.addWidget(self.log_text, stretch=1)
        
        # 底部按钮
        buttons_layout = QHBoxLayout()
        
        self.cancel_button = QPushButton("⏸️ 取消")
        self.cancel_button.setStyleSheet("""
            QPushButton {
                background-color: #f44336;
                color: white;
                border: none;
                border-radius: 4px;
                padding: 8px 16px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #d32f2f;
            }
        """)
        self.cancel_button.clicked.connect(self.cancel)
        buttons_layout.addWidget(self.cancel_button)
        
        buttons_layout.addStretch()
        
        self.close_button = QPushButton("✅ 完成")
        self.close_button.setStyleSheet("""
            QPushButton {
                background-color: #4caf50;
                color: white;
                border: none;
                border-radius: 4px;
                padding: 8px 16px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #45a049;
            }
        """)
        self.close_button.clicked.connect(self.accept)
        self.close_button.setEnabled(False)  # 初始禁用
        buttons_layout.addWidget(self.close_button)
        
        layout.addLayout(buttons_layout)
    
    def update_progress(self, current, success=False, failed=False, skipped=False, message=""):
        """更新进度"""
        self.current_count = current
        
        if success:
            self.success_count += 1
        elif failed:
            self.failed_count += 1
        elif skipped:
            self.skipped_count += 1
        
        # 更新进度条
        self.progress_bar.setValue(current)
        
        # 更新百分比
        percentage = int((current / self.total_count) * 100) if self.total_count > 0 else 0
        self.percentage_label.setText(f"{percentage}%")
        
        # 更新信息
        self.info_label.setText(f"正在处理: {current} / {self.total_count}")
        
        # 更新统计
        self.success_label.setText(f"✅ 成功: {self.success_count}")
        self.failed_label.setText(f"❌ 失败: {self.failed_count}")
        self.skipped_label.setText(f"⏭️ 跳过: {self.skipped_count}")
        
        # 添加日志
        if message:
            self.add_log(message)
        
        # 如果完成，启用关闭按钮
        if current >= self.total_count:
            self.cancel_button.setEnabled(False)
            self.close_button.setEnabled(True)
            self.set_completed()
    
    def add_log(self, message):
        """添加日志"""
        self.log_text.append(message)
        # 自动滚动到底部
        self.log_text.verticalScrollBar().setValue(
            self.log_text.verticalScrollBar().maximum()
        )
    
    def cancel(self):
        """取消批量匹配"""
        reply = QMessageBox.question(
            self,
            "确认取消",
            f"确定要取消批量匹配吗？\n\n"
            f"已处理: {self.current_count}/{self.total_count}\n"
            f"成功: {self.success_count}  失败: {self.failed_count}  跳过: {self.skipped_count}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        
        if reply == QMessageBox.StandardButton.Yes:
            self.cancelled = True
            self.add_log("\n⚠️ 用户取消了批量匹配")
            self.cancel_button.setEnabled(False)
            self.close_button.setEnabled(True)
    
    def is_cancelled(self):
        """是否已取消"""
        return self.cancelled
    
    def set_completed(self):
        """设置为完成状态"""
        title_label = self.findChild(QLabel)
        if title_label:
            if self.cancelled:
                title_label.setText("⚠️ 批量匹配已取消")
                title_label.setStyleSheet("""
                    font-size: 18px;
                    font-weight: bold;
                    color: #ff9800;
                    padding: 10px;
                """)
            else:
                title_label.setText("✅ 批量匹配已完成")
                title_label.setStyleSheet("""
                    font-size: 18px;
                    font-weight: bold;
                    color: #4caf50;
                    padding: 10px;
                """)
        
        # 添加完成统计
        self.add_log("\n" + "="*50)
        self.add_log("📊 批量匹配统计：")
        self.add_log(f"  总计: {self.total_count} 条")
        self.add_log(f"  ✅ 成功: {self.success_count} 条")
        self.add_log(f"  ❌ 失败: {self.failed_count} 条")
        self.add_log(f"  ⏭️ 跳过: {self.skipped_count} 条")
        self.add_log("="*50)


if __name__ == "__main__":
    # 测试代码
    import sys
    from PyQt6.QtWidgets import QApplication
    import time
    
    app = QApplication(sys.argv)
    
    dialog = BatchMatchDialog(10)
    dialog.show()
    
    # 模拟进度更新
    for i in range(1, 11):
        QTimer.singleShot(i * 500, lambda idx=i: dialog.update_progress(
            idx,
            success=(idx % 3 != 0),
            failed=(idx % 3 == 0),
            message=f"[G{idx}] 处理第 {idx} 个提示词..."
        ))
    
    sys.exit(app.exec())

