# -*- coding: utf-8 -*-
"""
视频处理对话框模块
提供视频上传、场景分析、提示词生成的完整UI
"""

import sys
import os
import logging
import asyncio
import base64
import json
from pathlib import Path
from typing import List, Optional
from datetime import datetime
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, 
                            QPushButton, QFileDialog, QGroupBox, QGridLayout,
                            QSpinBox, QDoubleSpinBox, QLineEdit, QPlainTextEdit,
                            QTabWidget, QWidget, QScrollArea, QCheckBox,
                            QProgressBar, QComboBox, QMessageBox, QFrame,
                            QRadioButton, QButtonGroup, QTextEdit, QApplication,
                            QGraphicsDropShadowEffect, QSplitter, QListWidget, QListWidgetItem,
                            QProgressDialog, QTableWidget, QTableWidgetItem)
from PyQt6.QtCore import Qt, QThread, pyqtSignal, QSize, QTimer
from PyQt6.QtGui import QPixmap, QImage, QColor, QGuiApplication
import cv2
import numpy as np
from PIL import Image

# 导入视频处理模块
from video_processor import VideoSceneDetector, SceneFrame, get_video_info

# 导入多账号池和批处理模块
from account_pool import get_account_pool, AccountPool
from batch_processor import BatchProcessor

# 导入中转API模块
from proxy_gemini_api import proxy_gemini_manager, ProxyGeminiAPI
from proxy_gemini_dialog import ProxyAPIConfigDialog

# Google AI Studio 相关
try:
    import google.generativeai as genai
    GOOGLE_AI_AVAILABLE = True
except ImportError:
    GOOGLE_AI_AVAILABLE = False
    logging.warning("Google Generative AI 未安装，AI提示词生成功能将不可用")


class VideoAnalysisThread(QThread):
    """视频快速分析线程 - 用于智能参数推荐"""
    finished = pyqtSignal(dict)  # 返回分析结果
    error = pyqtSignal(str)
    
    def __init__(self, video_path: str):
        super().__init__()
        self.video_path = video_path
        self._is_cancelled = False
    
    def cancel(self):
        """取消分析"""
        self._is_cancelled = True
    
    def run(self):
        """快速分析视频，采样部分帧计算平均差异"""
        try:
            cap = cv2.VideoCapture(self.video_path)
            if not cap.isOpened():
                self.error.emit("无法打开视频文件")
                return
            
            fps = cap.get(cv2.CAP_PROP_FPS)
            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            
            # 采样策略：每秒采样2帧，最多采样100帧
            sample_interval = max(1, int(fps / 2))
            max_samples = min(100, total_frames // sample_interval)
            
            diff_values = []
            prev_gray = None
            sampled_count = 0
            
            for i in range(0, total_frames, sample_interval):
                if self._is_cancelled:
                    break
                
                cap.set(cv2.CAP_PROP_POS_FRAMES, i)
                ret, frame = cap.read()
                if not ret:
                    break
                
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                
                if prev_gray is not None:
                    diff = cv2.absdiff(prev_gray, gray)
                    mean_diff = np.mean(diff) / 255.0
                    diff_values.append(mean_diff)
                
                prev_gray = gray
                sampled_count += 1
                
                if sampled_count >= max_samples:
                    break
            
            cap.release()
            
            if not diff_values:
                self.error.emit("视频分析失败：无法提取帧差异数据")
                return
            
            # 计算统计信息
            avg_diff = np.mean(diff_values)
            max_diff = np.max(diff_values)
            min_diff = np.min(diff_values)
            std_diff = np.std(diff_values)
            
            # 智能推荐参数
            # 使用平均值 + 0.5个标准差作为推荐阈值
            recommended_threshold = min(0.5, max(0.05, avg_diff + 0.5 * std_diff))
            
            # 根据视频帧率推荐最小场景长度
            recommended_min_length = max(5, int(fps * 0.5))  # 至少0.5秒
            
            result = {
                'avg_diff': avg_diff,
                'max_diff': max_diff,
                'min_diff': min_diff,
                'std_diff': std_diff,
                'recommended_threshold': recommended_threshold,
                'recommended_min_length': recommended_min_length,
                'sampled_frames': len(diff_values),
                'total_frames': total_frames,
                'fps': fps
            }
            
            self.finished.emit(result)
            
        except Exception as e:
            self.error.emit(f"分析视频时出错: {str(e)}")


class VideoProcessThread(QThread):
    """视频处理线程"""
    progress_updated = pyqtSignal(int, int, str)  # current, total, message
    finished = pyqtSignal(list)  # List[SceneFrame]
    error = pyqtSignal(str)
    
    def __init__(self, video_path: str, threshold: float, min_scene_length: int, 
                 use_interval: bool = False, interval: float = 2.0):
        super().__init__()
        self.video_path = video_path
        self.threshold = threshold
        self.min_scene_length = min_scene_length
        self.use_interval = use_interval
        self.interval = interval
        self._is_cancelled = False
    
    def cancel(self):
        """取消处理"""
        self._is_cancelled = True
        
    def run(self):
        try:
            detector = VideoSceneDetector(
                threshold=self.threshold,
                min_scene_length=self.min_scene_length
            )
            
            if self.use_interval:
                scenes = detector.extract_frames_at_intervals(
                    self.video_path,
                    interval_seconds=self.interval,
                    progress_callback=self.progress_updated.emit
                )
            else:
                scenes = detector.detect_scenes(
                    self.video_path,
                    progress_callback=self.progress_updated.emit
                )
            
            self.finished.emit(scenes)
        except Exception as e:
            logging.error(f"视频处理失败: {e}", exc_info=True)
            self.error.emit(str(e))


class ScenePreviewDialog(QDialog):
    """场景Hover预览对话框 - 优化尺寸和样式"""
    
    def __init__(self, scene_frame: SceneFrame, is_hover=True, parent=None):
        super().__init__(parent)
        self.scene_frame = scene_frame
        self.is_hover = is_hover
        
        # 设置为无边框、透明背景的对话框
        if is_hover:
            self.setWindowFlags(Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint)
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        else:
            self.setWindowTitle(f"场景 {scene_frame.scene_index + 1} 预览")
            self.setModal(False)
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0) if is_hover else layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(0 if is_hover else 10)
        
        # 创建容器（用于添加阴影和圆角）
        container = QFrame()
        container_layout = QVBoxLayout(container)
        container_layout.setContentsMargins(5, 5, 5, 5)
        container_layout.setSpacing(5)
        
        # 图片显示
        self.image_label = QLabel()
        self.image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image_label.setScaledContents(False)  # 不拉伸内容
        
        # 转换并显示图片（限制尺寸）
        if is_hover:
            # Hover预览：限制宽度300-400px
            self.set_scene_image_limited(scene_frame.frame, max_width=360)
        else:
            # 双击预览：较大尺寸
            self.set_scene_image_limited(scene_frame.frame, max_width=800)
        
        container_layout.addWidget(self.image_label)
        
        # 信息显示
        if not is_hover:
            info_text = f"场景 {scene_frame.scene_index + 1} | 帧号: {scene_frame.frame_number} | 时间: {scene_frame.timestamp:.2f}秒"
            info_label = QLabel(info_text)
            info_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            info_label.setStyleSheet("font-size: 14px; font-weight: bold; padding: 10px; background-color: #f0f0f0; border-radius: 6px;")
            container_layout.addWidget(info_label)
            
            # 关闭按钮
            close_button = QPushButton("关闭")
            close_button.clicked.connect(self.close)
            container_layout.addWidget(close_button)
        
        # 设置容器样式
        if is_hover:
            container.setStyleSheet("""
                QFrame {
                    background-color: white;
                    border: 2px solid #1976d2;
                    border-radius: 8px;
                }
                QLabel {
                    border: none;
                }
            """)
            # 注释掉阴影效果，避免崩溃
            # try:
            #     shadow = QGraphicsDropShadowEffect()
            #     shadow.setBlurRadius(20)
            #     shadow.setColor(QColor(0, 0, 0, 100))
            #     shadow.setOffset(0, 4)
            #     container.setGraphicsEffect(shadow)
            # except Exception as e:
            #     logging.warning(f"无法添加阴影效果: {e}")
        else:
            container.setStyleSheet("""
                QFrame {
                    background-color: #f5f5f5;
                    border: 1px solid #ddd;
                    border-radius: 8px;
                }
                QLabel {
                    border: 1px solid #ddd;
                    border-radius: 4px;
                }
            """)
        
        layout.addWidget(container)
        
        # 调整对话框大小以适应内容
        self.adjustSize()
    
    def set_scene_image_limited(self, cv_image: np.ndarray, max_width: int = 360):
        """设置场景图片，限制最大宽度并保持宽高比"""
        # OpenCV BGR to RGB
        rgb_image = cv2.cvtColor(cv_image, cv2.COLOR_BGR2RGB)
        h, w = rgb_image.shape[:2]
        
        # 计算缩放比例，保持宽高比
        if w > max_width:
            scale = max_width / w
            new_w = max_width
            new_h = int(h * scale)
        else:
            new_w = w
            new_h = h
        
        # 调整图片大小
        resized = cv2.resize(rgb_image, (new_w, new_h), interpolation=cv2.INTER_AREA)
        
        # 转换为QPixmap
        h, w, ch = resized.shape
        bytes_per_line = ch * w
        qt_image = QImage(resized.data, w, h, bytes_per_line, QImage.Format.Format_RGB888)
        pixmap = QPixmap.fromImage(qt_image)
        self.image_label.setPixmap(pixmap)
        self.image_label.setFixedSize(new_w, new_h)


class SceneFrameWidget(QFrame):
    """场景帧显示组件"""
    clicked = pyqtSignal(int)  # 发送场景索引
    hover_entered = pyqtSignal(object)  # 发送场景帧对象用于预览
    hover_left = pyqtSignal()  # 鼠标离开信号
    selection_changed = pyqtSignal()  # 选中状态改变信号
    
    def __init__(self, scene_frame: SceneFrame, parent=None):
        super().__init__(parent)
        self.scene_frame = scene_frame
        self.selected = False
        
        self.setFrameStyle(QFrame.Shape.Box | QFrame.Shadow.Plain)
        self.setLineWidth(2)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        
        # 设置widget属性以优化绘制，减少闪烁
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, False)
        self.setAutoFillBackground(True)
        
        # 启用鼠标跟踪以支持hover事件
        self.setMouseTracking(True)
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(5, 5, 5, 5)
        layout.setSpacing(5)
        
        # 图片缩略图
        self.image_label = QLabel()
        self.image_label.setFixedSize(240, 180)  # 固定容器大小
        self.image_label.setScaledContents(False)  # 不拉伸内容
        self.image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image_label.setMouseTracking(True)  # 启用鼠标跟踪
        
        # 转换OpenCV图像到QPixmap（保持宽高比）
        self.set_thumbnail_keep_aspect(scene_frame.frame, (240, 180))
        
        layout.addWidget(self.image_label)
        
        # 信息标签
        info_text = f"场景 {scene_frame.scene_index + 1} | 帧{scene_frame.frame_number} | {scene_frame.timestamp:.2f}s"
        self.info_label = QLabel(info_text)
        self.info_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.info_label.setStyleSheet("font-size: 11px; color: #666;")
        layout.addWidget(self.info_label)
        
        # 选中状态标签
        self.selected_label = QLabel("✓ 已选中")
        self.selected_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.selected_label.setStyleSheet("""
            font-size: 12px;
            font-weight: bold;
            color: #1976d2;
            background: white;
            border: 1px solid #1976d2;
            border-radius: 4px;
            padding: 3px 8px;
        """)
        layout.addWidget(self.selected_label)
        
        # 选择复选框（隐藏，通过点击卡片切换）
        self.checkbox = QCheckBox("")
        self.checkbox.setChecked(True)  # 默认全选
        self.checkbox.stateChanged.connect(self.on_checkbox_changed)
        self.checkbox.setVisible(False)  # 隐藏复选框
        
        # 初始化selected状态
        self.selected = True
        
        self.update_style()
    
    def set_thumbnail(self, cv_image: np.ndarray):
        """设置缩略图"""
        # OpenCV BGR to RGB
        rgb_image = cv2.cvtColor(cv_image, cv2.COLOR_BGR2RGB)
        h, w, ch = rgb_image.shape
        bytes_per_line = ch * w
        qt_image = QImage(rgb_image.data, w, h, bytes_per_line, QImage.Format.Format_RGB888)
        pixmap = QPixmap.fromImage(qt_image)
        self.image_label.setPixmap(pixmap)
    
    def set_thumbnail_keep_aspect(self, cv_image: np.ndarray, max_size: tuple):
        """设置缩略图，保持宽高比"""
        # OpenCV BGR to RGB
        rgb_image = cv2.cvtColor(cv_image, cv2.COLOR_BGR2RGB)
        h, w = rgb_image.shape[:2]
        max_w, max_h = max_size
        
        # 计算缩放比例，保持宽高比
        scale = min(max_w / w, max_h / h)
        new_w = int(w * scale)
        new_h = int(h * scale)
        
        # 调整图片大小
        resized = cv2.resize(rgb_image, (new_w, new_h), interpolation=cv2.INTER_AREA)
        
        # 转换为QPixmap
        h, w, ch = resized.shape
        bytes_per_line = ch * w
        qt_image = QImage(resized.data, w, h, bytes_per_line, QImage.Format.Format_RGB888)
        pixmap = QPixmap.fromImage(qt_image)
        self.image_label.setPixmap(pixmap)
    
    def on_checkbox_changed(self, state):
        """复选框状态改变"""
        self.selected = (state == Qt.CheckState.Checked)
        self.update_style()
        self.selection_changed.emit()  # 发送选中状态改变信号
        logging.debug(f"场景 {self.scene_frame.scene_index} 选中状态: {self.selected}")
    
    def enterEvent(self, event):
        """鼠标进入事件"""
        self.hover_entered.emit(self.scene_frame)
        super().enterEvent(event)
    
    def leaveEvent(self, event):
        """鼠标离开事件"""
        self.hover_left.emit()
        super().leaveEvent(event)
    
    def mousePressEvent(self, event):
        """点击卡片切换选中状态"""
        if event.button() == Qt.MouseButton.LeftButton:
            # 切换选中状态
            self.selected = not self.selected
            self.checkbox.setChecked(self.selected)
            self.update_style()
            logging.debug(f"点击场景 {self.scene_frame.scene_index}，选中状态: {self.selected}")
            self.clicked.emit(self.scene_frame.scene_index)
    
    def mouseDoubleClickEvent(self, event):
        """双击事件 - 打开大图预览"""
        if event.button() == Qt.MouseButton.LeftButton:
            preview_dialog = ScenePreviewDialog(self.scene_frame, is_hover=False, parent=self.parent())
            preview_dialog.show()
    
    def update_style(self):
        """更新样式"""
        if self.selected:
            self.setStyleSheet("""
                SceneFrameWidget {
                    border: 3px solid #1976d2;
                    border-radius: 10px;
                    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, 
                                                 stop:0 #e3f2fd, stop:1 #bbdefb);
                }
                SceneFrameWidget:hover {
                    border: 3px solid #1565c0;
                    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, 
                                                 stop:0 #bbdefb, stop:1 #90caf9);
                }
            """)
            self.selected_label.setVisible(True)
        else:
            self.setStyleSheet("""
                SceneFrameWidget {
                    border: 2px solid #ccc;
                    border-radius: 8px;
                    background-color: #f9f9f9;
                }
                SceneFrameWidget:hover {
                    border: 2px solid #999;
                    background-color: #f0f0f0;
                }
            """)
            self.selected_label.setVisible(False)


class VideoProcessDialog(QDialog):
    """视频处理对话框"""
    
    prompts_generated = pyqtSignal(list)  # 生成的提示词列表
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("🎬 视频场景分析与提示词生成")
        self.resize(1200, 800)
        self.setMinimumSize(1000, 700)
        
        # 设置窗口属性以防止闪烁
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, False)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, False)
        
        # 添加最小化功能
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowMinimizeButtonHint)
        
        # 保存主程序引用（重要：用于导入数据）
        self.main_window = parent
        
        # 简化的引用检查
        if self.main_window:
            logging.info(f"✅ 父窗口引用: {self.main_window.__class__.__name__}")
        else:
            logging.warning("⚠️ 父窗口为None")
        
        # 数据
        self.video_path = ""
        self.scene_frames: List[SceneFrame] = []
        self.scene_widgets: List[SceneFrameWidget] = []
        self.google_api_key = ""
        self.video_analysis_result = None  # 存储视频分析结果
        
        # 加载配置
        self.load_api_config()
        
        # 线程
        self.process_thread: Optional[VideoProcessThread] = None
        self.analysis_thread: Optional[VideoAnalysisThread] = None
        self.ai_generation_cancelled = False  # AI生成取消标志
        
        # hover预览相关
        self.hover_timer = QTimer()
        self.hover_timer.setSingleShot(True)
        self.hover_timer.timeout.connect(self.show_hover_preview)
        self.current_hover_frame = None
        self.hover_preview_dialog = None
        
        # 多账号池和批处理
        self.account_pool = get_account_pool()
        self.batch_processor = BatchProcessor(self.account_pool)
        self.batch_processor.task_started.connect(self._on_task_started)
        self.batch_processor.task_completed.connect(self._on_task_completed)
        self.batch_processor.group_started.connect(self._on_group_started)
        self.batch_processor.group_completed.connect(self._on_group_completed)
        self.batch_processor.all_completed.connect(self._on_all_completed)
        self.batch_processor.progress_updated.connect(self._on_progress_updated)
        
        # 批处理状态
        self.batch_progress_dialog = None
        self.batch_results = []
        self.batch_wait_timer = None
        
        self.setup_ui()
        self.load_settings()
        
        # 在UI创建完成后初始化账号列表
        self.refresh_account_list()
        
        # 验证信号连接状态
        self._verify_signal_connections()
    
    def _verify_signal_connections(self):
        """验证信号连接状态"""
        # 验证信号接收器数量
        receiver_count = self.receivers(self.prompts_generated)
        logging.info(f"📡 信号接收器数量: {receiver_count}")
        
        if receiver_count > 0:
            logging.info("✅ 信号已连接，数据将通过信号传递")
        else:
            logging.warning("⚠️ 信号未连接，数据导入可能失败")
    
    def setup_ui(self):
        """设置UI"""
        layout = QVBoxLayout(self)
        
        # 创建标签页
        self.tab_widget = QTabWidget()
        # 优化标签页切换，减少闪烁
        self.tab_widget.setDocumentMode(True)
        self.tab_widget.setUsesScrollButtons(True)
        
        # 标签页1：视频上传与检测
        self.create_upload_tab()
        
        # 标签页2：场景预览与选择
        self.create_preview_tab()
        
        # 标签页3：AI提示词生成
        self.create_ai_tab()
        
        # 标签页4：多账号管理
        self.create_account_tab()
        
        layout.addWidget(self.tab_widget)
        
        # 底部按钮
        button_layout = QHBoxLayout()
        
        # 直接导入按钮（新增）
        self.direct_import_button = QPushButton("📥 直接导入选中场景")
        self.direct_import_button.setEnabled(False)
        self.direct_import_button.setStyleSheet("""
            QPushButton {
                background-color: #2196f3;
                color: white;
                font-weight: bold;
                padding: 10px 20px;
                border-radius: 5px;
                font-size: 14px;
            }
            QPushButton:hover {
                background-color: #1976d2;
            }
            QPushButton:pressed {
                background-color: #0d47a1;
            }
            QPushButton:disabled {
                background-color: #bdbdbd;
                color: #757575;
            }
        """)
        self.direct_import_button.setToolTip("跳过AI生成，直接将选中的场景图片导入到主界面")
        self.direct_import_button.clicked.connect(self.direct_import_scenes)
        
        self.generate_button = QPushButton("✨ 生成提示词并导入")
        self.generate_button.setEnabled(False)
        self.generate_button.clicked.connect(self.generate_prompts)
        
        self.close_button = QPushButton("❌ 关闭")
        self.close_button.clicked.connect(self.reject)
        
        button_layout.addStretch()
        button_layout.addWidget(self.direct_import_button)
        button_layout.addWidget(self.generate_button)
        button_layout.addWidget(self.close_button)
        
        layout.addLayout(button_layout)
        
        # 应用样式
        self.apply_styles()
    
    def create_upload_tab(self):
        """创建视频上传标签页"""
        # 创建滚动区域
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        # 优化滚动区域，防止闪烁
        scroll_area.viewport().setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, False)
        
        widget = QWidget()
        widget.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, False)
        layout = QVBoxLayout(widget)
        layout.setSpacing(20)
        layout.setContentsMargins(20, 20, 20, 20)
        
        # 视频选择区域
        video_group = QGroupBox("📹 视频文件")
        video_layout = QVBoxLayout(video_group)
        
        file_layout = QHBoxLayout()
        file_layout.addWidget(QLabel("视频路径:"))
        self.video_path_input = QLineEdit()
        self.video_path_input.setPlaceholderText("请选择视频文件...")
        self.video_path_input.setReadOnly(True)
        file_layout.addWidget(self.video_path_input)
        
        self.select_video_button = QPushButton("📁 选择视频")
        self.select_video_button.clicked.connect(self.select_video)
        file_layout.addWidget(self.select_video_button)
        
        video_layout.addLayout(file_layout)
        
        # 视频信息显示
        self.video_info_label = QLabel("未选择视频")
        self.video_info_label.setStyleSheet("color: #666; padding: 10px; background-color: #f8f9fa; border-radius: 4px;")
        video_layout.addWidget(self.video_info_label)
        
        layout.addWidget(video_group)
        
        # 检测参数区域
        params_group = QGroupBox("⚙️ 场景检测参数")
        params_layout = QGridLayout(params_group)
        
        # 检测模式
        params_layout.addWidget(QLabel("检测模式:"), 0, 0)
        self.mode_combo = QComboBox()
        self.mode_combo.addItems(["智能场景检测", "固定时间间隔"])
        self.mode_combo.currentIndexChanged.connect(self.on_mode_changed)
        self.mode_combo.setFocusPolicy(Qt.FocusPolicy.StrongFocus)  # 需要点击才能获得焦点
        params_layout.addWidget(self.mode_combo, 0, 1)
        
        # 参数推荐下拉框（替换原来的4个按钮）
        params_layout.addWidget(QLabel("参数推荐:"), 0, 2)
        self.preset_combo = QComboBox()
        self.preset_combo.addItems([
            "手动设置",
            "🤖 智能推荐（自动分析）",
            "⚡ 高灵敏度（快节奏视频）",
            "⚙️ 标准灵敏度（普通视频）",
            "🎬 低灵敏度（慢镜头）"
        ])
        self.preset_combo.setEnabled(False)
        self.preset_combo.currentIndexChanged.connect(self.on_preset_changed)
        self.preset_combo.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.preset_combo.setToolTip(
            "智能推荐：基于视频内容自动分析\n"
            "高灵敏度：阈值0.05，适合快节奏、频繁切换的视频\n"
            "标准灵敏度：阈值0.15，适合大多数普通视频\n"
            "低灵敏度：阈值0.30，适合慢节奏、长镜头视频"
        )
        params_layout.addWidget(self.preset_combo, 0, 3)
        
        # 场景检测参数
        params_layout.addWidget(QLabel("检测灵敏度:"), 1, 0)
        self.threshold_spin = QDoubleSpinBox()
        self.threshold_spin.setRange(0.01, 0.5)
        self.threshold_spin.setValue(0.08)  # 降低默认阈值，提高敏感度
        self.threshold_spin.setSingleStep(0.01)
        self.threshold_spin.setSuffix(" (越小越敏感)")
        self.threshold_spin.setToolTip("场景变化检测阈值，建议范围0.05-0.2。如果检测不到场景，请降低此值")
        self.threshold_spin.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        params_layout.addWidget(self.threshold_spin, 1, 1)
        
        params_layout.addWidget(QLabel("最小场景长度:"), 1, 2)
        self.min_scene_spin = QSpinBox()
        self.min_scene_spin.setRange(5, 60)
        self.min_scene_spin.setValue(10)  # 降低最小场景长度
        self.min_scene_spin.setSuffix(" 帧")
        self.min_scene_spin.setToolTip("避免检测到过短的场景。如果检测不到场景，请降低此值")
        self.min_scene_spin.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        params_layout.addWidget(self.min_scene_spin, 1, 3)
        
        # 分析结果显示
        self.analysis_result_label = QLabel("")
        self.analysis_result_label.setStyleSheet("color: #0066cc; font-size: 12px; padding: 8px; background-color: #e3f2fd; border-radius: 4px; border-left: 3px solid #2196f3;")
        self.analysis_result_label.setWordWrap(True)
        self.analysis_result_label.setVisible(False)
        params_layout.addWidget(self.analysis_result_label, 2, 0, 1, 5)
        
        # 固定间隔参数
        params_layout.addWidget(QLabel("提取间隔:"), 3, 0)
        self.interval_spin = QDoubleSpinBox()
        self.interval_spin.setRange(0.1, 10.0)
        self.interval_spin.setValue(0.3)
        self.interval_spin.setSingleStep(0.1)
        self.interval_spin.setSuffix(" 秒")
        self.interval_spin.setEnabled(False)
        self.interval_spin.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        params_layout.addWidget(self.interval_spin, 3, 1)
        
        layout.addWidget(params_group)
        
        # 进度区域
        progress_group = QGroupBox("📊 处理进度")
        progress_layout = QVBoxLayout(progress_group)
        
        self.progress_bar = QProgressBar()
        self.progress_bar.setValue(0)
        progress_layout.addWidget(self.progress_bar)
        
        self.progress_label = QLabel("等待开始...")
        self.progress_label.setStyleSheet("color: #666;")
        progress_layout.addWidget(self.progress_label)
        
        layout.addWidget(progress_group)
        
        # 调试信息显示
        self.debug_label = QLabel("")
        self.debug_label.setStyleSheet("color: #666; font-size: 12px; padding: 5px; background-color: #f8f9fa; border-radius: 4px;")
        self.debug_label.setWordWrap(True)
        self.debug_label.setVisible(False)
        layout.addWidget(self.debug_label)
        
        # 开始分析按钮
        self.start_button = QPushButton("🚀 开始分析视频")
        self.start_button.setEnabled(False)
        self.start_button.clicked.connect(self.start_analysis)
        self.start_button.setMinimumHeight(40)
        layout.addWidget(self.start_button)
        
        # 使用提示
        tips_group = QGroupBox("💡 使用提示")
        tips_layout = QVBoxLayout(tips_group)
        tips_text = QLabel("""
<b>支持的视频格式:</b> MP4, AVI, MOV, MKV 等常见格式<br><br>
<b>检测模式说明:</b><br>
• <b>智能场景检测:</b> 自动识别场景变化（推荐），适合剧情类视频<br>
• <b>固定时间间隔:</b> 按固定时间间隔提取帧，适合演讲、教程类视频<br><br>
<b>参数调整建议:</b><br>
• 如果场景检测太多，提高灵敏度数值<br>
• 如果场景检测太少，降低灵敏度数值
        """)
        tips_text.setWordWrap(True)
        tips_text.setStyleSheet("color: #666; padding: 10px; background-color: #f8f9fa; border-radius: 4px;")
        tips_layout.addWidget(tips_text)
        layout.addWidget(tips_group)
        
        layout.addStretch()
        
        # 将内容widget设置到滚动区域
        scroll_area.setWidget(widget)
        
        self.tab_widget.addTab(scroll_area, "📹 视频上传")
    
    def create_preview_tab(self):
        """创建场景预览标签页"""
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setSpacing(16)
        layout.setContentsMargins(20, 20, 20, 20)
        
        # 顶部控制栏
        control_layout = QHBoxLayout()
        
        self.scene_count_label = QLabel("未检测场景")
        self.scene_count_label.setStyleSheet("font-weight: bold; font-size: 14px;")
        control_layout.addWidget(self.scene_count_label)
        
        control_layout.addStretch()
        
        self.select_all_button = QPushButton("✅ 全选")
        self.select_all_button.clicked.connect(self.select_all_scenes)
        control_layout.addWidget(self.select_all_button)
        
        self.deselect_all_button = QPushButton("⬜ 取消全选")
        self.deselect_all_button.clicked.connect(self.deselect_all_scenes)
        control_layout.addWidget(self.deselect_all_button)
        
        self.invert_selection_button = QPushButton("🔄 反选")
        self.invert_selection_button.clicked.connect(self.invert_selection)
        control_layout.addWidget(self.invert_selection_button)
        
        # 添加下载按钮
        self.download_button = QPushButton("💾 下载选中")
        self.download_button.setStyleSheet("""
            QPushButton {
                background-color: #4caf50;
                color: white;
                font-weight: bold;
                padding: 8px 16px;
                border-radius: 5px;
            }
            QPushButton:hover {
                background-color: #45a049;
            }
            QPushButton:pressed {
                background-color: #3d8b40;
            }
        """)
        self.download_button.clicked.connect(self.download_selected_scenes)
        control_layout.addWidget(self.download_button)
        
        layout.addLayout(control_layout)
        
        # 场景预览网格
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        # 设置滚动区域属性以减少闪烁
        scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        scroll_area.viewport().setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, False)
        
        self.scenes_container = QWidget()
        # 设置容器属性以优化绘制
        self.scenes_container.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, False)
        self.scenes_layout = QGridLayout(self.scenes_container)
        self.scenes_layout.setSpacing(15)
        self.scenes_layout.setContentsMargins(10, 10, 10, 10)
        
        # 占位符
        placeholder = QLabel("请先在「视频上传」标签页中分析视频")
        placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        placeholder.setStyleSheet("color: #999; font-size: 16px; padding: 50px;")
        self.scenes_layout.addWidget(placeholder, 0, 0)
        
        scroll_area.setWidget(self.scenes_container)
        layout.addWidget(scroll_area)
        
        self.tab_widget.addTab(widget, "🖼️ 场景预览")
    
    def create_ai_tab(self):
        """创建AI提示词生成标签页"""
        # 创建滚动区域
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        # 优化滚动区域，防止闪烁
        scroll_area.viewport().setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, False)
        
        widget = QWidget()
        widget.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, False)
        layout = QVBoxLayout(widget)
        layout.setSpacing(20)
        layout.setContentsMargins(20, 20, 20, 20)
        
        # API类型选择
        api_type_group = QGroupBox("🚀 API 类型选择")
        api_type_layout = QVBoxLayout(api_type_group)
        
        # 使用下拉框替代单选按钮
        api_type_layout.addWidget(QLabel("选择API调用方式:"))
        self.api_type_combo = QComboBox()
        self.api_type_combo.addItem("🌐 中转API - 突破限制", "proxy")
        self.api_type_combo.addItem("🔑 直接API - Google AI Studio", "direct")
        self.api_type_combo.setCurrentIndex(0)  # 默认选择中转API
        self.api_type_combo.currentTextChanged.connect(self.on_api_type_changed)
        api_type_layout.addWidget(self.api_type_combo)
        
        layout.addWidget(api_type_group)
        
        # Google AI Studio配置
        self.api_group = QGroupBox("🔑 Google AI Studio 配置")
        api_layout = QVBoxLayout(self.api_group)
        
        key_layout = QHBoxLayout()
        key_layout.addWidget(QLabel("API Key:"))
        self.google_api_input = QLineEdit()
        self.google_api_input.setPlaceholderText("请输入 Google AI Studio API Key...")
        self.google_api_input.setEchoMode(QLineEdit.EchoMode.Password)
        key_layout.addWidget(self.google_api_input)
        
        self.show_key_checkbox = QCheckBox("显示")
        self.show_key_checkbox.stateChanged.connect(self.toggle_api_key_visibility)
        key_layout.addWidget(self.show_key_checkbox)
        
        self.test_api_button = QPushButton("🔍 测试连接")
        self.test_api_button.clicked.connect(self.test_google_api)
        key_layout.addWidget(self.test_api_button)
        
        api_layout.addLayout(key_layout)
        
        # API获取提示
        api_tips = QLabel('💡 <a href="https://aistudio.google.com/apikey">点击这里获取免费API Key</a>')
        api_tips.setOpenExternalLinks(True)
        api_tips.setStyleSheet("color: #1976d2; padding: 5px;")
        api_layout.addWidget(api_tips)
        
        layout.addWidget(self.api_group)
        
        # 中转API配置
        self.proxy_group = QGroupBox("🌐 中转API配置")
        proxy_layout = QVBoxLayout(self.proxy_group)
        
        proxy_info_layout = QHBoxLayout()
        proxy_info_layout.addWidget(QLabel("当前配置:"))
        self.proxy_status_label = QLabel("未配置")
        self.proxy_status_label.setStyleSheet("color: #ff9800; font-weight: bold;")
        proxy_info_layout.addWidget(self.proxy_status_label)
        proxy_info_layout.addStretch()
        
        self.proxy_config_button = QPushButton("⚙️ 配置中转API")
        self.proxy_config_button.clicked.connect(self.open_proxy_config)
        self.proxy_config_button.setStyleSheet("""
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
        proxy_info_layout.addWidget(self.proxy_config_button)
        
        proxy_layout.addLayout(proxy_info_layout)
        
        # 中转API说明
        proxy_tips = QLabel("💡 通过中转站API调用Gemini Pro，突破免费账号限制，支持更高配额")
        proxy_tips.setStyleSheet("color: #666; padding: 5px; font-size: 12px;")
        proxy_layout.addWidget(proxy_tips)
        
        layout.addWidget(self.proxy_group)
        
        # 初始状态
        self.proxy_group.setVisible(False)
        
        # 提示词模板配置
        template_group = QGroupBox("📝 提示词生成模板")
        template_layout = QVBoxLayout(template_group)
        
        template_layout.addWidget(QLabel("AI生成提示 (可自定义):"))
        self.template_edit = QPlainTextEdit()
        self.template_edit.setPlaceholderText("输入提示模板...")
        
        # 加载保存的模板
        self.load_template_config()
        
        self.template_edit.setMinimumHeight(250)
        template_layout.addWidget(self.template_edit)
        
        # 添加保存按钮
        template_buttons = QHBoxLayout()
        save_template_btn = QPushButton("💾 保存模板")
        save_template_btn.clicked.connect(self.save_template_config)
        template_buttons.addWidget(save_template_btn)
        template_buttons.addStretch()
        template_layout.addLayout(template_buttons)
        
        layout.addWidget(template_group)
        
        # 生成选项
        options_group = QGroupBox("⚙️ 生成选项")
        options_layout = QGridLayout(options_group)
        
        options_layout.addWidget(QLabel("AI模型:"), 0, 0)
        self.model_combo = QComboBox()
        self.model_combo.addItems(["gemini-1.5-flash", "gemini-1.5-pro", "gemini-2.0-flash-exp", "models/gemini-2.5-pro"])
        self.model_combo.setCurrentText("models/gemini-2.5-pro")
        self.model_combo.setFocusPolicy(Qt.FocusPolicy.StrongFocus)  # 需要点击才能获得焦点
        options_layout.addWidget(self.model_combo, 0, 1)
        
        options_layout.addWidget(QLabel("温度参数:"), 0, 2)
        self.temperature_spin = QDoubleSpinBox()
        self.temperature_spin.setRange(0.0, 2.0)
        self.temperature_spin.setValue(0.4)
        self.temperature_spin.setSingleStep(0.1)
        self.temperature_spin.setToolTip("较低的温度使输出更确定，较高的温度使输出更随机")
        self.temperature_spin.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        options_layout.addWidget(self.temperature_spin, 0, 3)
        
        layout.addWidget(options_group)
        
        # 批量处理设置
        batch_group = QGroupBox("📦 批量处理设置")
        batch_layout = QGridLayout(batch_group)
        
        batch_layout.addWidget(QLabel("批量大小:"), 0, 0)
        self.batch_size_spin = QSpinBox()
        self.batch_size_spin.setRange(1, 50)
        self.batch_size_spin.setValue(25)  # 默认25张
        self.batch_size_spin.setSuffix(" 张/批次")
        self.batch_size_spin.setToolTip("单次批量处理的图片数量，建议20-30张")
        self.batch_size_spin.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        batch_layout.addWidget(self.batch_size_spin, 0, 1)
        
        batch_layout.addWidget(QLabel("请求间隔:"), 1, 0)
        self.request_interval_spin = QSpinBox()
        self.request_interval_spin.setRange(0, 10)
        self.request_interval_spin.setValue(1)
        self.request_interval_spin.setSuffix(" 秒")
        self.request_interval_spin.setToolTip("API请求之间的间隔时间，避免频率限制（0=无间隔）")
        self.request_interval_spin.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        batch_layout.addWidget(self.request_interval_spin, 1, 1)
        
        batch_layout.addWidget(QLabel("失败重试:"), 0, 2)
        self.max_retries_spin = QSpinBox()
        self.max_retries_spin.setRange(0, 5)
        self.max_retries_spin.setValue(2)
        self.max_retries_spin.setSuffix(" 次")
        self.max_retries_spin.setToolTip("单张图片生成失败时的最大重试次数")
        self.max_retries_spin.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        batch_layout.addWidget(self.max_retries_spin, 0, 3)
        
        batch_layout.addWidget(QLabel("容错模式:"), 1, 2)
        self.error_handling_combo = QComboBox()
        self.error_handling_combo.addItem("继续处理", "continue")
        self.error_handling_combo.addItem("停止批次", "stop")
        self.error_handling_combo.setToolTip("单张图片失败后的处理方式：\n• 继续处理：跳过失败项继续\n• 停止批次：立即停止")
        self.error_handling_combo.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        batch_layout.addWidget(self.error_handling_combo, 1, 3)
        
        layout.addWidget(batch_group)
        
        # 使用说明
        tips_group = QGroupBox("💡 使用说明")
        tips_layout = QVBoxLayout(tips_group)
        tips_text = QLabel("""
<b>Google AI Studio 免费配额:</b><br>
• Gemini 1.5 Flash: 每分钟 15 个请求，每天 1500 个请求<br>
• Gemini 1.5 Pro: 每分钟 2 个请求，每天 50 个请求<br><br>
<b>提示词模板说明:</b><br>
• 可以自定义提示词生成格式<br>
• 系统会将场景图片发送给AI，根据模板生成描述<br>
• 建议使用明确的格式要求，获得更标准的输出<br><br>
<b>注意事项:</b><br>
• API调用可能需要几秒钟时间<br>
• 如果选择场景过多，可能会超出免费配额限制<br>
• 建议每次处理不超过50个场景
        """)
        tips_text.setWordWrap(True)
        tips_text.setStyleSheet("color: #666; padding: 10px; background-color: #f8f9fa; border-radius: 4px;")
        tips_layout.addWidget(tips_text)
        layout.addWidget(tips_group)
        
        layout.addStretch()
        
        # 将内容widget设置到滚动区域
        scroll_area.setWidget(widget)
        
        self.tab_widget.addTab(scroll_area, "🤖 AI配置")
        
        # 应用延迟加载的配置
        
        # 1. 设置API类型
        if hasattr(self, '_pending_api_type'):
            if self._pending_api_type == 'proxy':
                # 设置为中转API
                for i in range(self.api_type_combo.count()):
                    if self.api_type_combo.itemData(i) == 'proxy':
                        self.api_type_combo.setCurrentIndex(i)
                        logging.info("✅ API类型设置为: 中转API")
                        break
            else:
                # 设置为直接API
                for i in range(self.api_type_combo.count()):
                    if self.api_type_combo.itemData(i) == 'direct':
                        self.api_type_combo.setCurrentIndex(i)
                        logging.info("✅ API类型设置为: 直接API")
                        break
        
        # 2. 设置直接API配置
        if hasattr(self, '_pending_direct_config') and self._pending_direct_config:
            if 'api_key' in self._pending_direct_config:
                self.google_api_input.setText(self._pending_direct_config['api_key'])
            if 'model' in self._pending_direct_config:
                self.model_combo.setCurrentText(self._pending_direct_config['model'])
        
        # 3. 设置温度参数
        if hasattr(self, '_pending_temperature'):
            self.temperature_spin.setValue(self._pending_temperature)
        
        # 4. 设置批量处理参数
        if hasattr(self, '_pending_batch_size'):
            self.batch_size_spin.setValue(self._pending_batch_size)
        if hasattr(self, '_pending_request_interval'):
            self.request_interval_spin.setValue(self._pending_request_interval)
        if hasattr(self, '_pending_max_retries'):
            self.max_retries_spin.setValue(self._pending_max_retries)
        if hasattr(self, '_pending_error_handling'):
            for i in range(self.error_handling_combo.count()):
                if self.error_handling_combo.itemData(i) == self._pending_error_handling:
                    self.error_handling_combo.setCurrentIndex(i)
                    break
        
        # 5. 初始化API类型显示状态（这会显示/隐藏相应的配置组）
        self.on_api_type_changed()
        
        # 6. 更新中转API状态显示
        self.update_proxy_status()
        
        logging.info("✅ AI配置界面初始化完成")
    
    def create_account_tab(self):
        """创建多账号管理标签页 - 参照设置中心密钥库布局"""
        account_widget = QWidget()
        layout = QVBoxLayout(account_widget)
        layout.setSpacing(16)
        layout.setContentsMargins(20, 20, 20, 20)
        
        # 顶部操作区域
        top_layout = QHBoxLayout()
        
        top_layout.addWidget(QLabel("账号管理:"))
        
        self.new_account_button = QPushButton("➕ 新建账号")
        self.edit_account_button = QPushButton("📝 编辑账号")
        self.delete_account_button = QPushButton("🗑️ 删除账号")
        self.test_account_button = QPushButton("🧪 检测账号")
        
        self.new_account_button.clicked.connect(self.add_account)
        self.edit_account_button.clicked.connect(self.edit_selected_account)
        self.delete_account_button.clicked.connect(self.delete_selected_account)
        self.test_account_button.clicked.connect(self.test_selected_account)
        
        top_layout.addWidget(self.new_account_button)
        top_layout.addWidget(self.edit_account_button)
        top_layout.addWidget(self.delete_account_button)
        top_layout.addWidget(self.test_account_button)
        top_layout.addStretch()
        
        layout.addLayout(top_layout)
        
        # 主要内容区域
        main_splitter = QSplitter(Qt.Orientation.Horizontal)
        
        # 左侧：账号列表
        left_widget = QWidget()
        left_layout = QVBoxLayout(left_widget)
        
        left_layout.addWidget(QLabel("账号列表"))
        self.account_list = QListWidget()
        self.account_list.setMinimumWidth(220)
        self.account_list.currentItemChanged.connect(self.on_account_changed)
        left_layout.addWidget(self.account_list)
        
        # 右侧：账号详情
        right_widget = QWidget()
        right_layout = QVBoxLayout(right_widget)
        
        # 账号详情标题
        right_layout.addWidget(QLabel("账号详情"))
        
        # 详情显示区域
        self.account_details_widget = QWidget()
        details_layout = QGridLayout(self.account_details_widget)
        
        # 账号名称
        details_layout.addWidget(QLabel("名称:"), 0, 0)
        self.account_detail_name = QLabel("--")
        self.account_detail_name.setStyleSheet("font-weight: bold; color: #1976d2;")
        details_layout.addWidget(self.account_detail_name, 0, 1)
        
        # API Key
        details_layout.addWidget(QLabel("API Key:"), 1, 0)
        key_value_layout = QHBoxLayout()
        self.account_detail_key = QLabel("--")
        self.account_detail_key.setStyleSheet("font-family: monospace; background-color: #f5f5f5; padding: 5px; border-radius: 3px;")
        key_value_layout.addWidget(self.account_detail_key)
        
        self.toggle_key_button = QPushButton("👁️")
        self.toggle_key_button.setMaximumWidth(40)
        self.toggle_key_button.clicked.connect(self.toggle_key_visibility)
        key_value_layout.addWidget(self.toggle_key_button)
        
        details_layout.addLayout(key_value_layout, 1, 1)
        
        # 状态
        details_layout.addWidget(QLabel("状态:"), 2, 0)
        self.account_detail_status = QLabel("--")
        details_layout.addWidget(self.account_detail_status, 2, 1)
        
        # 调用次数
        details_layout.addWidget(QLabel("调用次数:"), 3, 0)
        self.account_detail_calls = QLabel("--")
        details_layout.addWidget(self.account_detail_calls, 3, 1)
        
        # 最后使用时间
        details_layout.addWidget(QLabel("最后使用:"), 4, 0)
        self.account_detail_last_used = QLabel("--")
        details_layout.addWidget(self.account_detail_last_used, 4, 1)
        
        right_layout.addWidget(self.account_details_widget)
        
        # 使用说明
        tips_layout = QVBoxLayout()
        tips_label = QLabel("""
<b>使用说明:</b><br>
• 点击"新建账号"添加新的Google AI Studio账号<br>
• 为每个账号设置容易识别的名称<br>
• 支持多个账号自动切换和配额管理<br>
• 免费版每分钟限制2次调用，多账号可提高效率<br>
• 账号信息会安全保存在本地配置文件中
        """)
        tips_label.setWordWrap(True)
        tips_label.setStyleSheet("color: #666; background-color: #f8f9fa; padding: 10px; border-radius: 6px; font-size: 12px;")
        tips_layout.addWidget(tips_label)
        
        right_layout.addLayout(tips_layout)
        
        # 将左右两部分添加到分割器
        main_splitter.addWidget(left_widget)
        main_splitter.addWidget(right_widget)
        main_splitter.setSizes([300, 600])  # 设置左右比例
        
        layout.addWidget(main_splitter)
        
        self.tab_widget.addTab(account_widget, "🔑 多账号")
        
        # 初始化账号列表
        self.refresh_account_list()
        self.refresh_account_status()
    
    def add_account(self):
        """添加新账号"""
        from PyQt6.QtWidgets import QInputDialog
        from PyQt6.QtCore import QTimer
        import threading
        
        try:
            name, ok1 = QInputDialog.getText(self, "添加账号", "请输入账号名称:")
            if not ok1 or not name.strip():
                logging.info("用户取消输入账号名称")
                return
            
            api_key, ok2 = QInputDialog.getText(self, "添加账号", "请输入API Key:", QLineEdit.EchoMode.Password)
            if not ok2 or not api_key.strip():
                logging.info("用户取消输入API Key")
                return
            
            # 直接添加账号，不显示进度提示
            def _add_account_worker(name, api_key):
                """在后台线程中执行账号添加操作"""
                try:
                    logging.info(f"开始添加账号流程: {name}")
                    
                    # 在后台线程中执行可能阻塞的操作
                    success = self.account_pool.add_account(name.strip(), api_key.strip())
                    logging.info(f"账号添加结果: {success}")
                    
                    # 使用QTimer.singleShot确保UI更新在主线程中执行
                    if success:
                        QTimer.singleShot(0, lambda: self._on_account_added_success(name))
                    else:
                        QTimer.singleShot(0, lambda: self._on_account_added_failure(name))
                        
                except Exception as e:
                    logging.error(f"添加账号过程中发生错误: {e}", exc_info=True)
                    QTimer.singleShot(0, lambda: self._on_account_added_error(str(e)))
            
            # 在后台线程中执行账号添加
            thread = threading.Thread(target=_add_account_worker, args=(name, api_key), daemon=True)
            thread.start()
                
        except Exception as e:
            logging.error(f"添加账号UI操作发生错误: {e}", exc_info=True)
            QMessageBox.critical(self, "错误", f"添加账号时发生错误：\n{str(e)}")
    
    def _show_adding_progress(self):
        """显示添加进度提示"""
        try:
            # 创建一个简单的进度提示
            self.adding_progress = QMessageBox(self)
            self.adding_progress.setWindowTitle("添加账号")
            self.adding_progress.setText("正在添加账号，请稍候...")
            self.adding_progress.setStandardButtons(QMessageBox.StandardButton.NoButton)
            self.adding_progress.show()
            self.adding_progress.repaint()
            
            # 设置超时定时器（5秒）
            self.adding_timeout_timer = QTimer()
            self.adding_timeout_timer.timeout.connect(self._on_adding_timeout)
            self.adding_timeout_timer.setSingleShot(True)
            self.adding_timeout_timer.start(5000)  # 5秒超时
            
        except Exception as e:
            logging.error(f"显示进度提示失败: {e}")
    
    def _hide_adding_progress(self):
        """隐藏添加进度提示"""
        try:
            # 停止超时定时器
            if hasattr(self, 'adding_timeout_timer') and self.adding_timeout_timer:
                self.adding_timeout_timer.stop()
                self.adding_timeout_timer = None
            
            if hasattr(self, 'adding_progress') and self.adding_progress:
                self.adding_progress.close()
                self.adding_progress = None
        except Exception as e:
            logging.error(f"隐藏进度提示失败: {e}")
    
    def _on_adding_timeout(self):
        """添加账号超时处理"""
        try:
            logging.warning("账号添加操作超时")
            self._hide_adding_progress()
            QMessageBox.warning(self, "超时", "账号添加操作超时，请检查网络连接或重试")
        except Exception as e:
            logging.error(f"超时处理失败: {e}")
    
    def _on_account_added_success(self, name):
        """账号添加成功回调"""
        try:
            logging.info("账号添加成功")
            QMessageBox.information(self, "成功", f"账号 {name} 添加成功！\n✅ 账号已保存，可直接使用。\n✅ 下次启动时自动加载。\n💡 如需验证账号，可点击测试按钮。")
            
            # 强制刷新界面
            self.refresh_account_list()
            self.refresh_account_status()
            
            # 确保UI更新
            QApplication.processEvents()
            
            logging.info("账号添加流程完成")
        except Exception as e:
            logging.error(f"账号添加成功回调失败: {e}", exc_info=True)
            QMessageBox.critical(self, "错误", f"刷新界面时发生错误：\n{str(e)}")
    
    def _on_account_added_failure(self, name):
        """账号添加失败回调"""
        try:
            logging.warning("账号添加失败")
            QMessageBox.warning(self, "失败", f"账号 {name} 添加失败，请检查API Key格式")
        except Exception as e:
            logging.error(f"账号添加失败回调失败: {e}", exc_info=True)
    
    def _on_account_added_error(self, error_msg):
        """账号添加错误回调"""
        try:
            QMessageBox.critical(self, "错误", f"添加账号时发生错误：\n{error_msg}")
        except Exception as e:
            logging.error(f"账号添加错误回调失败: {e}", exc_info=True)
    
    def remove_account(self, account_name: str):
        """删除账号"""
        reply = QMessageBox.question(
            self, "确认删除", 
            f"确定要删除账号 {account_name} 吗？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        
        if reply == QMessageBox.StandardButton.Yes:
            # 从账号池中删除
            for i, account in enumerate(self.account_pool.accounts):
                if account.name == account_name:
                    del self.account_pool.accounts[i]
                    break
            
            QMessageBox.information(self, "成功", f"账号 {account_name} 已删除")
            self.refresh_account_list()
            self.refresh_account_status()
    
    def refresh_account_list(self):
        """刷新账号列表"""
        # 检查account_list是否已创建
        if not hasattr(self, 'account_list') or self.account_list is None:
            logging.warning("account_list未初始化，跳过刷新")
            return
        
        try:
            logging.info(f"开始刷新账号列表，当前账号数: {len(self.account_pool.accounts)}")
            
            # 清空现有列表
            self.account_list.clear()
            logging.info("已清空账号列表")
            
            # 添加账号项到列表
            added_count = 0
            for i, account in enumerate(self.account_pool.accounts):
                try:
                    item = QListWidgetItem(account.name)
                    item.setData(Qt.ItemDataRole.UserRole, account)
                    self.account_list.addItem(item)
                    added_count += 1
                    logging.info(f"添加账号到列表: {account.name} (第{added_count}个)")
                except Exception as e:
                    logging.error(f"添加账号 {account.name} 到列表失败: {e}")
                    continue
            
            # 如果没有账号，显示提示
            if self.account_list.count() == 0:
                item = QListWidgetItem("暂无账号，点击'新建账号'添加")
                item.setFlags(Qt.ItemFlag.NoItemFlags)  # 不可选择
                self.account_list.addItem(item)
                logging.info("账号列表为空，显示提示信息")
            else:
                # 如果有账号，选择第一个
                self.account_list.setCurrentRow(0)
                logging.info(f"账号列表刷新完成，共 {self.account_list.count()} 个账号，成功添加 {added_count} 个")
                
                # 强制更新显示
                self.account_list.repaint()
                
        except Exception as e:
            logging.error(f"刷新账号列表失败: {e}", exc_info=True)
    
    def on_account_changed(self, current_item, previous_item):
        """账号选择改变时的处理"""
        if current_item and current_item.data(Qt.ItemDataRole.UserRole):
            account = current_item.data(Qt.ItemDataRole.UserRole)
            self.update_account_details(account)
        else:
            self.clear_account_details()
    
    def update_account_details(self, account):
        """更新账号详情显示"""
        self.account_detail_name.setText(account.name)
        
        # 显示API Key（默认隐藏）
        self.account_detail_key.setText("*" * len(account.api_key))
        self.key_visible = False
        
        # 更新状态（默认账号为可用状态）
        if account.is_active:
            status_text = "✅ 可用"
            status_color = "#27ae60"
        else:
            status_text = "❌ 已禁用"
            status_color = "#e74c3c"
            
        if account.quota_reset_time and account.is_tested:
            from datetime import datetime
            now = datetime.now()
            if now < account.quota_reset_time:
                remaining = (account.quota_reset_time - now).total_seconds()
                status_text = f"⏳ 限制中 ({remaining:.0f}s)"
                status_color = "#f39c12"
        
        self.account_detail_status.setText(status_text)
        self.account_detail_status.setStyleSheet(f"color: {status_color}; font-weight: bold;")
        
        # 调用次数
        if account.is_tested:
            self.account_detail_calls.setText(f"{account.call_count}/2")
        else:
            self.account_detail_calls.setText("--")
        
        # 最后使用时间
        if account.last_used:
            from datetime import datetime
            last_used_str = account.last_used.strftime("%Y-%m-%d %H:%M:%S")
            self.account_detail_last_used.setText(last_used_str)
        else:
            self.account_detail_last_used.setText("从未使用")
    
    def clear_account_details(self):
        """清空账号详情显示"""
        self.account_detail_name.setText("--")
        self.account_detail_key.setText("--")
        self.account_detail_status.setText("--")
        self.account_detail_calls.setText("--")
        self.account_detail_last_used.setText("--")
    
    def toggle_key_visibility(self):
        """切换API Key显示/隐藏"""
        current_item = self.account_list.currentItem()
        if current_item and current_item.data(Qt.ItemDataRole.UserRole):
            account = current_item.data(Qt.ItemDataRole.UserRole)
            if not hasattr(self, 'key_visible'):
                self.key_visible = False
            
            if self.key_visible:
                self.account_detail_key.setText("*" * len(account.api_key))
                self.toggle_key_button.setText("👁️")
                self.key_visible = False
            else:
                self.account_detail_key.setText(account.api_key)
                self.toggle_key_button.setText("🙈")
                self.key_visible = True
    
    def edit_selected_account(self):
        """编辑选中的账号"""
        current_item = self.account_list.currentItem()
        if not current_item or not current_item.data(Qt.ItemDataRole.UserRole):
            QMessageBox.warning(self, "提示", "请先选择一个账号")
            return
        
        account = current_item.data(Qt.ItemDataRole.UserRole)
        self._edit_account(account.name)
    
    def delete_selected_account(self):
        """删除选中的账号"""
        current_item = self.account_list.currentItem()
        if not current_item or not current_item.data(Qt.ItemDataRole.UserRole):
            QMessageBox.warning(self, "提示", "请先选择一个账号")
            return
        
        account = current_item.data(Qt.ItemDataRole.UserRole)
        self.remove_account(account.name)
    
    def test_selected_account(self):
        """检测选中的账号"""
        current_item = self.account_list.currentItem()
        if not current_item or not current_item.data(Qt.ItemDataRole.UserRole):
            QMessageBox.warning(self, "提示", "请先选择一个账号")
            return
        
        account = current_item.data(Qt.ItemDataRole.UserRole)
        self._test_account(account.name)
    
    
    def refresh_account_status(self):
        """刷新账号池状态"""
        try:
            status = self.account_pool.get_pool_status()
            
            status_text = f"总账号数: {status['total_accounts']} | 活跃账号: {status['active_accounts']}\n\n"
            
            for account_info in status['accounts_detail']:
                status_text += f"📱 {account_info['name']}\n"
                status_text += f"   状态: {'✅ 可用' if account_info['can_use_now'] else '❌ 不可用'}\n"
                status_text += f"   调用次数: {account_info['call_count']}/{account_info['quota_limit']}\n"
                if account_info['last_used']:
                    status_text += f"   最后使用: {account_info['last_used']}\n"
                if account_info['quota_reset_time']:
                    status_text += f"   配额重置: {account_info['quota_reset_time']}\n"
                status_text += "\n"
            
            # 更新账号详情显示
            current_item = self.account_list.currentItem()
            if current_item and current_item.data(Qt.ItemDataRole.UserRole):
                account = current_item.data(Qt.ItemDataRole.UserRole)
                self.update_account_details(account)
            
            # 新的界面设计中不再需要status_label，状态信息显示在账号详情中
            logging.info(f"账号池状态更新: {status_text}")
                
        except Exception as e:
            logging.error(f"刷新账号状态失败: {e}")
            # 如果出错，至少尝试更新账号详情显示
            try:
                current_item = self.account_list.currentItem()
                if current_item and current_item.data(Qt.ItemDataRole.UserRole):
                    account = current_item.data(Qt.ItemDataRole.UserRole)
                    self.update_account_details(account)
            except Exception as e2:
                logging.error(f"更新账号详情失败: {e2}")
    
    def apply_styles(self):
        """应用样式"""
        self.setStyleSheet("""
            QTabWidget::pane {
                border: 1px solid #ddd;
                border-radius: 8px;
                background-color: white;
            }
            
            QTabBar::tab {
                background-color: #f0f0f0;
                padding: 12px 20px;
                margin-right: 2px;
                border-top-left-radius: 6px;
                border-top-right-radius: 6px;
                font-weight: 500;
            }
            
            QTabBar::tab:selected {
                background-color: white;
                border-bottom: 2px solid #1976d2;
                color: #1976d2;
            }
            
            QTabBar::tab:hover {
                background-color: #e3f2fd;
            }
            
            QGroupBox {
                font-weight: bold;
                border: 2px solid #ddd;
                border-radius: 8px;
                margin-top: 1ex;
                padding-top: 10px;
                background-color: white;
            }
            
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 5px 0 5px;
                color: #333;
            }
            
            QPushButton {
                background-color: #1976d2;
                color: white;
                border: none;
                padding: 8px 16px;
                border-radius: 6px;
                font-weight: 500;
            }
            
            QPushButton:hover {
                background-color: #1565c0;
            }
            
            QPushButton:pressed {
                background-color: #0d47a1;
            }
            
            QPushButton:disabled {
                background-color: #ccc;
            }
        """)
    
    def on_mode_changed(self, index):
        """检测模式改变"""
        is_interval_mode = (index == 1)
        self.threshold_spin.setEnabled(not is_interval_mode)
        self.min_scene_spin.setEnabled(not is_interval_mode)
        self.interval_spin.setEnabled(is_interval_mode)
    
    def select_video(self):
        """选择视频文件"""
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "选择视频文件",
            "",
            "视频文件 (*.mp4 *.avi *.mov *.mkv *.flv *.wmv);;所有文件 (*.*)"
        )
        
        if file_path:
            self.video_path = file_path
            self.video_path_input.setText(file_path)
            self.start_button.setEnabled(True)
            
            # 获取并显示视频信息
            info = get_video_info(file_path)
            if info:
                info_text = (f"✅ 视频已加载\n"
                           f"分辨率: {info['width']}x{info['height']} | "
                           f"帧率: {info['fps']:.2f} FPS | "
                           f"总帧数: {info['frame_count']} | "
                           f"时长: {info['duration']:.2f}秒")
                self.video_info_label.setText(info_text)
                self.video_info_label.setStyleSheet("color: #2e7d32; padding: 10px; background-color: #e8f5e9; border-radius: 4px; font-weight: bold;")
                
                # 启用参数推荐下拉框
                self.preset_combo.setEnabled(True)
            else:
                self.video_info_label.setText("⚠️ 无法读取视频信息")
                self.video_info_label.setStyleSheet("color: #c62828; padding: 10px; background-color: #ffebee; border-radius: 4px;")
    
    def on_preset_changed(self, index):
        """参数推荐下拉框改变"""
        if index == 0:  # 手动设置
            return
        elif index == 1:  # 智能推荐
            self.smart_recommend_parameters()
        elif index == 2:  # 高灵敏度
            self.apply_preset(0.05, 8, "高灵敏度")
        elif index == 3:  # 标准灵敏度
            self.apply_preset(0.15, 15, "标准")
        elif index == 4:  # 低灵敏度
            self.apply_preset(0.3, 25, "低灵敏度")
        
        # 重置下拉框到"手动设置"（避免重复触发）
        self.preset_combo.blockSignals(True)
        self.preset_combo.setCurrentIndex(0)
        self.preset_combo.blockSignals(False)
    
    def smart_recommend_parameters(self):
        """智能推荐参数"""
        if not self.video_path:
            return
        
        try:
            # 禁用下拉框，防止重复点击
            self.preset_combo.setEnabled(False)
            self.analysis_result_label.setVisible(False)
            
            # 显示分析中状态
            self.progress_label.setText("🔄 正在智能分析视频...")
            QApplication.processEvents()
            
            # 创建并启动分析线程
            self.analysis_thread = VideoAnalysisThread(self.video_path)
            self.analysis_thread.finished.connect(self.on_analysis_finished)
            self.analysis_thread.error.connect(self.on_analysis_error)
            self.analysis_thread.start()
            
        except Exception as e:
            logging.error(f"启动智能分析失败: {e}", exc_info=True)
            self.preset_combo.setEnabled(True)
            self.progress_label.setText("等待开始...")
            QMessageBox.critical(self, "错误", f"启动智能分析失败：\n{str(e)}")
    
    def on_analysis_finished(self, result: dict):
        """分析完成"""
        try:
            self.video_analysis_result = result
            
            # 应用推荐的参数
            self.threshold_spin.setValue(result['recommended_threshold'])
            self.min_scene_spin.setValue(result['recommended_min_length'])
            
            # 显示分析结果
            result_text = (
                f"📊 智能分析完成！\n"
                f"• 采样帧数: {result['sampled_frames']}/{result['total_frames']}\n"
                f"• 平均帧差异: {result['avg_diff']:.4f} (标准差: {result['std_diff']:.4f})\n"
                f"• 推荐阈值: {result['recommended_threshold']:.3f} (当前已自动应用)\n"
                f"• 推荐最小场景长度: {result['recommended_min_length']}帧"
            )
            self.analysis_result_label.setText(result_text)
            self.analysis_result_label.setVisible(True)
            
            # 恢复控件状态
            self.preset_combo.setEnabled(True)
            self.progress_label.setText("等待开始...")
            
            QMessageBox.information(
                self,
                "智能推荐完成",
                f"已根据视频内容推荐最佳参数！\n\n"
                f"推荐阈值: {result['recommended_threshold']:.3f}\n"
                f"推荐最小场景长度: {result['recommended_min_length']}帧\n\n"
                f"这些参数已自动应用，您可以直接开始分析，或手动调整参数。"
            )
            
        except Exception as e:
            logging.error(f"处理分析结果失败: {e}", exc_info=True)
            self.preset_combo.setEnabled(True)
            self.progress_label.setText("等待开始...")
            QMessageBox.critical(self, "错误", f"处理分析结果时出错：\n{str(e)}")
    
    def on_analysis_error(self, error_msg: str):
        """分析出错"""
        try:
            self.preset_combo.setEnabled(True)
            self.progress_label.setText("等待开始...")
            QMessageBox.warning(self, "分析失败", f"视频分析时出错：\n{error_msg}")
        except Exception as e:
            logging.error(f"处理分析错误失败: {e}", exc_info=True)
    
    def apply_preset(self, threshold: float, min_scene_length: int, preset_name: str = "预设"):
        """应用预设参数"""
        try:
            self.threshold_spin.setValue(threshold)
            self.min_scene_spin.setValue(min_scene_length)
            self.analysis_result_label.setText(
                f"✅ 已应用{preset_name}参数：阈值={threshold:.3f}, 最小场景长度={min_scene_length}帧"
            )
            self.analysis_result_label.setVisible(True)
            self.analysis_result_label.setStyleSheet(
                "color: #2e7d32; font-size: 12px; padding: 8px; "
                "background-color: #e8f5e9; border-radius: 4px; border-left: 3px solid #4caf50;"
            )
        except Exception as e:
            logging.error(f"应用预设参数失败: {e}", exc_info=True)
    
    def start_analysis(self):
        """开始分析视频"""
        if not self.video_path:
            QMessageBox.warning(self, "提示", "请先选择视频文件")
            return
        
        # 禁用按钮
        self.start_button.setEnabled(False)
        self.select_video_button.setEnabled(False)
        
        # 重置进度
        self.progress_bar.setValue(0)
        self.progress_label.setText("正在初始化...")
        
        # 创建处理线程
        use_interval = (self.mode_combo.currentIndex() == 1)
        self.process_thread = VideoProcessThread(
            video_path=self.video_path,
            threshold=self.threshold_spin.value(),
            min_scene_length=self.min_scene_spin.value(),
            use_interval=use_interval,
            interval=self.interval_spin.value()
        )
        
        self.process_thread.progress_updated.connect(self.on_progress_updated)
        self.process_thread.finished.connect(self.on_analysis_finished)
        self.process_thread.error.connect(self.on_analysis_error)
        
        self.process_thread.start()
    
    def on_progress_updated(self, current, total, message):
        """进度更新"""
        try:
            if total > 0:
                progress = int((current / total) * 100)
                self.progress_bar.setValue(progress)
            self.progress_label.setText(message)
            
            # 显示调试信息
            if "检测到场景" in message or "差异统计" in message or "超过阈值" in message:
                self.debug_label.setVisible(True)
                self.debug_label.setText(f"调试信息: {message}")
            elif "完成" in message:
                self.debug_label.setVisible(True)
                self.debug_label.setText(f"分析完成: {message}")
        except Exception as e:
            logging.error(f"更新进度失败: {e}", exc_info=True)
    
    def on_analysis_finished(self, scenes: List[SceneFrame]):
        """分析完成"""
        try:
            logging.info(f"场景分析完成，检测到 {len(scenes)} 个场景")
            
            self.scene_frames = scenes
            self.start_button.setEnabled(True)
            self.select_video_button.setEnabled(True)
            
            # 显示结果
            self.scene_count_label.setText(f"✅ 检测到 {len(scenes)} 个场景")
            self.progress_label.setText(f"✅ 分析完成！共检测到 {len(scenes)} 个场景")
            self.progress_bar.setValue(100)
            
            # 更新场景预览
            logging.info("开始更新场景预览...")
            self.update_scene_preview()
            logging.info("场景预览更新完成")
            
            # 切换到预览标签页
            logging.info("切换到场景选择标签页")
            self.tab_widget.setCurrentIndex(1)
            
            logging.info("场景分析流程全部完成")
            
        except Exception as e:
            logging.error(f"处理分析完成事件失败: {e}", exc_info=True)
            QMessageBox.critical(self, "错误", f"处理分析结果时出错：\n{str(e)}\n\n请查看日志文件获取详细信息。")
        
        # 启用生成按钮和直接导入按钮
        self.generate_button.setEnabled(True)
        self.direct_import_button.setEnabled(True)
        
        QMessageBox.information(self, "完成", f"场景分析完成！\n共检测到 {len(scenes)} 个场景")
    
    def on_analysis_error(self, error_msg):
        """分析出错"""
        self.start_button.setEnabled(True)
        self.select_video_button.setEnabled(True)
        self.progress_label.setText(f"❌ 分析失败: {error_msg}")
        QMessageBox.critical(self, "错误", f"视频分析失败：\n{error_msg}")
    
    def update_scene_preview(self):
        """更新场景预览"""
        try:
            # 暂停布局更新以减少闪烁
            self.scenes_container.setUpdatesEnabled(False)
            
            # 清空现有内容
            while self.scenes_layout.count():
                item = self.scenes_layout.takeAt(0)
                if item.widget():
                    try:
                        item.widget().deleteLater()
                    except Exception as e:
                        logging.error(f"删除widget失败: {e}")
            
            self.scene_widgets.clear()
            
            # 添加场景组件
            cols = 3  # 每行3个
            for i, scene in enumerate(self.scene_frames):
                try:
                    widget = SceneFrameWidget(scene)
                    widget.clicked.connect(self.on_scene_clicked)
                    widget.hover_entered.connect(self.on_scene_hover_entered)
                    widget.hover_left.connect(self.on_scene_hover_left)
                    widget.selection_changed.connect(self.update_selection_count)
                    self.scene_widgets.append(widget)
                
                    row = i // cols
                    col = i % cols
                    self.scenes_layout.addWidget(widget, row, col)
                except Exception as e:
                    logging.error(f"创建场景widget {i} 失败: {e}", exc_info=True)
                    continue
            
            # 更新选中计数
            self.update_selection_count()
                    
        except Exception as e:
            logging.error(f"更新场景预览失败: {e}", exc_info=True)
            QMessageBox.critical(self, "错误", f"更新场景预览时出错：\n{str(e)}")
        finally:
            # 恢复布局更新
            try:
                self.scenes_container.setUpdatesEnabled(True)
                self.scenes_container.update()
            except Exception as e:
                logging.error(f"恢复场景容器更新失败: {e}")
    
    def on_scene_clicked(self, scene_index):
        """场景点击事件"""
        # 可以在这里添加大图预览功能
        pass
    
    def on_scene_hover_entered(self, scene_frame):
        """场景hover进入事件"""
        # 临时禁用hover预览，避免崩溃
        # self.current_hover_frame = scene_frame
        # self.hover_timer.start(500)
        pass
    
    def on_scene_hover_left(self):
        """场景hover离开事件"""
        self.hover_timer.stop()
        self.current_hover_frame = None
        if self.hover_preview_dialog:
            self.hover_preview_dialog.close()
            self.hover_preview_dialog = None
    
    def show_hover_preview(self):
        """显示hover预览"""
        if self.current_hover_frame:
            # 关闭之前的预览
            if self.hover_preview_dialog:
                self.hover_preview_dialog.close()
            
            # 创建新的hover预览对话框
            self.hover_preview_dialog = ScenePreviewDialog(self.current_hover_frame, is_hover=True, parent=self)
            
            # 获取屏幕尺寸和鼠标位置
            screen = QGuiApplication.primaryScreen().geometry()
            cursor_pos = QGuiApplication.cursor().pos()
            
            # 显示对话框以获取其实际大小
            self.hover_preview_dialog.show()
            preview_size = self.hover_preview_dialog.size()
            
            # 计算最佳位置（鼠标右侧，不超出屏幕）
            x = cursor_pos.x() + 20
            y = cursor_pos.y() + 20
            
            # 检查是否超出屏幕右边界
            if x + preview_size.width() > screen.right():
                x = cursor_pos.x() - preview_size.width() - 20
            
            # 检查是否超出屏幕下边界
            if y + preview_size.height() > screen.bottom():
                y = cursor_pos.y() - preview_size.height() - 20
            
            # 设置预览窗口位置
            self.hover_preview_dialog.move(x, y)
    
    def select_all_scenes(self):
        """全选场景"""
        for widget in self.scene_widgets:
            widget.checkbox.setChecked(True)
            widget.selected = True
            widget.update_style()
        self.update_selection_count()
    
    def deselect_all_scenes(self):
        """取消全选"""
        for widget in self.scene_widgets:
            widget.checkbox.setChecked(False)
            widget.selected = False
            widget.update_style()
        self.update_selection_count()
    
    def invert_selection(self):
        """反选"""
        for widget in self.scene_widgets:
            new_state = not widget.checkbox.isChecked()
            widget.checkbox.setChecked(new_state)
            widget.selected = new_state
            widget.update_style()
        self.update_selection_count()
    
    def update_selection_count(self):
        """更新选中场景数量显示"""
        if not hasattr(self, 'scene_widgets') or not self.scene_widgets:
            return
            
        selected_count = sum(1 for widget in self.scene_widgets if widget.selected)
        total_count = len(self.scene_widgets)
        
        if hasattr(self, 'scene_count_label'):
            self.scene_count_label.setText(f"已选中 {selected_count}/{total_count} 个场景")
    
    def direct_import_scenes(self):
        """直接导入选中的场景到主界面（不生成提示词）"""
        try:
            logging.info("=" * 60)
            logging.info("开始直接导入选中场景")
            logging.info("=" * 60)
            
            # 获取选中的场景
            selected_scenes = []
            for widget in self.scene_widgets:
                if widget.selected:
                    selected_scenes.append(widget.scene_frame)
            
            logging.info(f"选中场景数量: {len(selected_scenes)}")
            
            if not selected_scenes:
                QMessageBox.warning(self, "提示", "请至少选择一个场景")
                return
            
            # 简化提示 - 只提示没有AI生成提示语，然后直接导入
            QMessageBox.information(
                self,
                "直接导入场景",
                f"正在导入 {len(selected_scenes)} 个场景到主界面\n\n注意：没有AI生成提示语，需要手动填写"
            )
            
            # 构建提示词数据列表
            prompts_data = []
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            
            for i, scene in enumerate(selected_scenes):
                try:
                    logging.info(f"开始处理场景 {i+1}/{len(selected_scenes)} (索引: {getattr(scene, 'scene_index', i)})")
                    
                    # 保存场景图片到original_frames文件夹
                    original_frames_dir = Path("original_frames")
                    original_frames_dir.mkdir(exist_ok=True)
                    
                    # 生成唯一文件名
                    image_filename = f"G{i+1}.png"
                    image_path = original_frames_dir / image_filename
                    
                    # 保存图片
                    frame_rgb = cv2.cvtColor(scene.frame, cv2.COLOR_BGR2RGB)
                    image = Image.fromarray(frame_rgb)
                    image.save(image_path, 'PNG', quality=100, optimize=False)
                    
                    logging.info(f"已保存场景图片: {image_path}")
                    
                    # 构建提示词数据（空提示词，只有图片）
                    prompt_data = {
                        'prompt': '',  # 空白提示词
                        'video_prompt': '',  # 空视频提示词
                        'original_image': str(image_path),  # 原始图片路径
                        'reference_images': [],  # 空参考图
                        'group_number': f"G{i+1}",  # 图片编号
                        'first_frame_prompt': '',  # 首帧提示词
                        'video_prompt_text': ''  # 视频提示词
                    }
                    
                    prompts_data.append(prompt_data)
                    logging.info(f"场景 {i+1} 数据处理完成，组编号: G{i+1}")
                    
                except Exception as e:
                    logging.error(f"处理场景 {scene.scene_index} 失败: {e}", exc_info=True)
                    QMessageBox.warning(
                        self,
                        "警告",
                        f"场景 {scene.scene_index} 处理失败，已跳过\n错误: {str(e)}"
                    )
            
            if not prompts_data:
                QMessageBox.warning(self, "失败", "没有成功处理任何场景")
                return
            
            # 发送信号给主窗口
            try:
                logging.info("=" * 60)
                logging.info("准备发送数据到主窗口")
                logging.info(f"数据条数: {len(prompts_data)}")
                for i, data in enumerate(prompts_data):
                    logging.info(f"数据 {i+1}: 组编号={data.get('group_number', 'N/A')}, 图片={data.get('original_image', 'N/A')}")
                logging.info("=" * 60)
                
                self.prompts_generated.emit(prompts_data)
                logging.info("信号发送成功")
            except Exception as e:
                logging.error(f"发送信号失败: {e}", exc_info=True)
                QMessageBox.critical(self, "错误", f"导入场景失败：\n{str(e)}")
                return
            
            # 直接关闭对话框，进入主界面
            QApplication.processEvents()
            self.accept()
            
        except Exception as e:
            logging.error(f"直接导入场景失败: {e}", exc_info=True)
            QMessageBox.critical(self, "错误", f"直接导入场景失败：\n{str(e)}")
    
    def download_selected_scenes(self):
        """下载选中的场景图片到用户指定的文件夹"""
        try:
            # 获取选中的场景
            selected_scenes = []
            for widget in self.scene_widgets:
                if widget.selected:
                    selected_scenes.append(widget.scene_frame)
            
            if not selected_scenes:
                QMessageBox.warning(self, "提示", "请至少选择一个场景")
                return
            
            # 让用户选择保存文件夹
            folder_path = QFileDialog.getExistingDirectory(
                self,
                "选择保存文件夹",
                "",
                QFileDialog.Option.ShowDirsOnly
            )
            
            if not folder_path:
                return  # 用户取消
            
            # 确认下载
            reply = QMessageBox.question(
                self,
                "确认下载",
                f"将下载 {len(selected_scenes)} 张高清场景图片到：\n{folder_path}\n\n是否继续？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
            )
            
            if reply == QMessageBox.StandardButton.No:
                return
            
            # 开始下载
            success_count = 0
            failed_count = 0
            
            for i, scene in enumerate(selected_scenes):
                try:
                    # 生成文件名
                    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                    filename = f"scene_{scene.scene_index}_{timestamp}_{i+1}.png"
                    save_path = Path(folder_path) / filename
                    
                    # 保存图片（高清原图）
                    # scene.frame 是 numpy array (BGR格式)
                    # 转换为RGB再保存
                    frame_rgb = cv2.cvtColor(scene.frame, cv2.COLOR_BGR2RGB)
                    image = Image.fromarray(frame_rgb)
                    image.save(save_path, 'PNG', quality=100, optimize=False)
                    
                    success_count += 1
                    logging.info(f"已保存场景图片: {save_path}")
                    
                except Exception as e:
                    failed_count += 1
                    logging.error(f"保存场景 {scene.scene_index} 失败: {e}", exc_info=True)
            
            # 显示结果
            if failed_count == 0:
                QMessageBox.information(
                    self,
                    "下载完成",
                    f"✅ 成功下载 {success_count} 张高清场景图片！\n\n保存位置：\n{folder_path}"
                )
            else:
                QMessageBox.warning(
                    self,
                    "下载完成（有错误）",
                    f"✅ 成功：{success_count} 张\n❌ 失败：{failed_count} 张\n\n保存位置：\n{folder_path}\n\n请查看日志文件获取详细信息。"
                )
            
        except Exception as e:
            logging.error(f"批量下载场景失败: {e}", exc_info=True)
            QMessageBox.critical(self, "错误", f"批量下载场景失败：\n{str(e)}")
    
    def toggle_api_key_visibility(self, state):
        """切换API Key可见性"""
        if state == Qt.CheckState.Checked.value:
            self.google_api_input.setEchoMode(QLineEdit.EchoMode.Normal)
        else:
            self.google_api_input.setEchoMode(QLineEdit.EchoMode.Password)
    
    def on_api_type_changed(self):
        """API类型切换处理"""
        current_data = self.api_type_combo.currentData()
        if current_data == "direct":
            self.api_group.setVisible(True)
            self.proxy_group.setVisible(False)
        else:  # proxy
            self.api_group.setVisible(False)
            self.proxy_group.setVisible(True)
            self.update_proxy_status()
            
            # 如果选择中转API，自动保存配置
            self.save_api_config()
    
    def open_proxy_config(self):
        """打开中转API配置对话框"""
        dialog = ProxyAPIConfigDialog(self)
        dialog.config_updated.connect(self.update_proxy_status)
        dialog.exec()
    
    def update_proxy_status(self):
        """更新中转API状态显示"""
        current_client = proxy_gemini_manager.get_current_client()
        if current_client:
            self.proxy_status_label.setText("✅ 已配置")
            self.proxy_status_label.setStyleSheet("color: #4caf50; font-weight: bold;")
        else:
            self.proxy_status_label.setText("❌ 未配置")
            self.proxy_status_label.setStyleSheet("color: #f44336; font-weight: bold;")
    
    def test_google_api(self):
        """测试Google API连接"""
        if not GOOGLE_AI_AVAILABLE:
            QMessageBox.warning(self, "错误", "Google Generative AI 库未安装\n请运行: pip install google-generativeai")
            return
        
        api_key = self.google_api_input.text().strip()
        if not api_key:
            QMessageBox.warning(self, "提示", "请输入API Key")
            return
        
        try:
            genai.configure(api_key=api_key)
            model = genai.GenerativeModel(self.model_combo.currentText())
            response = model.generate_content("测试连接")
            
            # 测试成功后立即保存配置
            try:
                self.save_settings()
                logging.info("API测试成功，配置已保存")
            except Exception as save_err:
                logging.error(f"保存配置失败: {save_err}", exc_info=True)
            
            QMessageBox.information(self, "成功", "✅ API连接测试成功！\n配置已自动保存\n\n可以使用AI生成功能")
        except Exception as e:
            logging.error(f"API测试失败: {e}", exc_info=True)
            QMessageBox.critical(self, "错误", f"API连接失败：\n{str(e)}")
    
    def generate_prompts(self):
        """生成提示词（支持中转API和直接API模式）"""
        try:
            # 自动保存配置
            self.save_api_config()
            
            # 检查API类型选择
            current_data = self.api_type_combo.currentData()
            if current_data == "proxy":
                logging.info("=== 开始生成提示词流程（中转API模式） ===")
                self._generate_prompts_with_proxy_api()
            else:
                logging.info("=== 开始生成提示词流程（直接API多账号批处理模式） ===")
                self._generate_prompts_with_direct_api()
            
        except Exception as e:
            error_msg = str(e)
            logging.error(f"generate_prompts 总体异常: {error_msg}", exc_info=True)
            QMessageBox.critical(self, "严重错误", 
                f"生成提示词时发生严重错误：\n{error_msg}\n\n"
                f"请查看日志文件 sora_generator.log 获取详细信息")
    
    def _generate_prompts_with_proxy_api(self):
        """使用中转API生成提示词"""
        try:
            # 检查中转API是否配置
            current_client = proxy_gemini_manager.get_current_client()
            if not current_client:
                QMessageBox.warning(
                    self, "提示", 
                    "请先配置中转API\n\n"
                    "点击「⚙️ 配置中转API」按钮进行配置"
                )
                return
            
            # 获取选中的场景
            selected_scenes = self._get_selected_scenes()
            if not selected_scenes:
                return
            
            # 显示批量处理信息
            reply = QMessageBox.question(
                self,
                "确认批量生成",
                f"将为 {len(selected_scenes)} 个场景生成提示词\n\n"
                f"📊 中转API模式：\n"
                f"• 一次性处理所有场景\n"
                f"• 无配额限制\n"
                f"• 快速生成提示词\n\n"
                f"是否开始批量生成？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
            )
            
            if reply == QMessageBox.StandardButton.No:
                logging.info("用户取消中转API批量生成")
                return
            
            # 开始批量处理
            self._start_proxy_batch_generation(selected_scenes)
            
        except Exception as e:
            logging.error(f"中转API生成提示词失败: {e}", exc_info=True)
            QMessageBox.critical(self, "错误", f"中转API生成提示词失败：\n{str(e)}")
    
    def _generate_prompts_with_direct_api(self):
        """使用直接API生成提示词"""
        try:
            # 检查账号池
            if not self.account_pool.accounts:
                QMessageBox.warning(
                    self, "提示", 
                    "请先在「多账号」标签页中配置至少一个Google AI Studio账号\n\n"
                    "建议配置2-3个免费账号以获得最佳效果"
                )
                self.tab_widget.setCurrentIndex(3)  # 切换到多账号标签页
                return
            
            if not GOOGLE_AI_AVAILABLE:
                logging.error("Google Generative AI 库未安装")
                QMessageBox.warning(self, "错误", "Google Generative AI 库未安装\n请运行: pip install google-generativeai")
                return
            
            # 获取选中的场景
            selected_scenes = self._get_selected_scenes()
            if not selected_scenes:
                return
            
            # 检查账号池状态
            status = self.account_pool.get_pool_status()
            if status['active_accounts'] == 0:
                QMessageBox.warning(
                    self, "提示", 
                    "当前没有可用的账号\n\n"
                    "所有账号都处于配额限制状态，请稍后再试"
                )
                return
            
            # 记录直接API批量生成开始
            logging.info("=" * 60)
            logging.info("开始直接API批量生成")
            logging.info(f"处理场景数量: {len(selected_scenes)}")
            logging.info(f"可用账号数量: {status['active_accounts']}")
            logging.info(f"提示词模板: {self.template_edit.toPlainText()[:100]}...")
            logging.info(f"温度参数: {self.temperature_spin.value()}")
            logging.info("=" * 60)
            
            # 显示批处理信息
            estimated_time = (len(selected_scenes) + 1) // 2 * 60  # 每2个场景一组，每组间隔1分钟
            estimated_minutes = estimated_time // 60
            estimated_seconds = estimated_time % 60
            
            time_str = f"{estimated_minutes}分{estimated_seconds}秒" if estimated_minutes > 0 else f"{estimated_seconds}秒"
            
            reply = QMessageBox.question(
                self,
                "确认批处理生成",
                f"将为 {len(selected_scenes)} 个场景生成提示词\n\n"
                f"📊 批处理信息：\n"
                f"• 每2个场景一组，组间间隔1分钟\n"
                f"• 预计总时间：{time_str}\n"
                f"• 使用账号数：{status['active_accounts']}个\n"
                f"• 自动切换账号避免配额限制\n\n"
                f"是否开始批处理？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
            )
            
            if reply == QMessageBox.StandardButton.No:
                logging.info("用户取消批处理生成")
                return
            
            # 开始批处理
            self._start_batch_generation(selected_scenes)
            
        except Exception as e:
            error_msg = str(e)
            logging.error(f"generate_prompts 总体异常: {error_msg}", exc_info=True)
            QMessageBox.critical(self, "严重错误", 
                f"生成提示词时发生严重错误：\n{error_msg}\n\n"
                f"请查看日志文件 sora_generator.log 获取详细信息")
    
    def _start_batch_generation(self, scenes: List[SceneFrame]):
        """开始批处理生成"""
        try:
            # 设置任务处理函数
            self.batch_processor.set_task_processor(self._process_single_scene)
            
            # 添加任务到批处理器
            batch_id = self.batch_processor.add_tasks(scenes)
            logging.info(f"批处理任务已创建: {batch_id}")
            
            # 创建批处理进度对话框
            self._create_batch_progress_dialog(len(scenes))
            
            # 显示等待状态
            if self.batch_progress_dialog:
                self.batch_status_label.setText("批处理任务已创建，正在等待执行...")
                self.batch_wait_label.setText("⏰ 第一个批次将在1分钟后开始执行")
                
                # 启动等待时间更新定时器
                self.batch_wait_timer = QTimer()
                self.batch_wait_timer.timeout.connect(self._update_wait_time)
                self.batch_wait_timer.start(1000)  # 每秒更新一次
            
            # 更新账号状态显示
            self._update_account_status_display()
            
            # 开始处理
            success = self.batch_processor.start_processing()
            if not success:
                QMessageBox.warning(self, "错误", "无法启动批处理，请检查配置")
                return
            
            logging.info("批处理已开始")
            
        except Exception as e:
            logging.error(f"启动批处理失败: {e}", exc_info=True)
            QMessageBox.critical(self, "错误", f"启动批处理失败：\n{str(e)}")
    
    def _update_account_status_display(self):
        """更新账号状态显示"""
        try:
            from api_call_manager import get_api_call_manager
            
            call_manager = get_api_call_manager(self.account_pool)
            if not call_manager:
                self.account_status_label.setText("账号状态: 未初始化")
                return
            
            status = call_manager.get_account_status()
            
            # 构建状态文本
            status_text = f"总账号: {status['total_accounts']} | "
            status_text += f"可用: {status['active_accounts']} | "
            status_text += f"配额超限: {status['quota_exceeded_accounts']} | "
            status_text += f"错误禁用: {status['error_disabled_accounts']}"
            
            # 添加详细账号信息
            if status['account_details']:
                status_text += "\n\n详细状态:"
                for account in status['account_details']:
                    name = account['name']
                    if account['is_active']:
                        if account['quota_reset_time']:
                            reset_time = account['quota_reset_time'].strftime("%H:%M:%S")
                            status_text += f"\n• {name}: 配额超限 (重置时间: {reset_time})"
                        else:
                            calls = account['call_count']
                            status_text += f"\n• {name}: 可用 (当前分钟调用: {calls}/2)"
                    else:
                        errors = account['error_count']
                        status_text += f"\n• {name}: 禁用 (错误次数: {errors})"
            
            self.account_status_label.setText(status_text)
            
        except Exception as e:
            logging.error(f"更新账号状态显示失败: {e}")
            self.account_status_label.setText(f"账号状态: 更新失败 - {str(e)}")
    
    def _process_single_scene(self, scene_data: SceneFrame, account) -> tuple[bool, str]:
        """处理单个场景（批处理任务函数）"""
        try:
            # 检查是否使用中转API
            current_data = self.api_type_combo.currentData()
            if current_data == "proxy":
                return self._process_with_proxy_api(scene_data)
            else:  # direct
                return self._process_with_direct_api(scene_data, account)
            
        except Exception as e:
            logging.error(f"处理场景失败: {e}", exc_info=True)
            return False, f"处理失败: {str(e)}"
    
    def _process_with_proxy_api(self, scene_data: SceneFrame) -> tuple[bool, str]:
        """使用中转API处理场景"""
        try:
            # 记录开始处理
            logging.info("=" * 50)
            logging.info(f"开始使用中转API处理场景 {scene_data.scene_index}")
            
            # 检查场景数据
            if not scene_data:
                error_msg = "场景数据为空"
                logging.error(error_msg)
                return False, error_msg
            
            if not hasattr(scene_data, 'frame') or scene_data.frame is None:
                error_msg = "场景帧数据为空"
                logging.error(error_msg)
                return False, error_msg
            
            logging.info(f"场景数据: scene_index={scene_data.scene_index}, "
                        f"frame_number={scene_data.frame_number}")
            logging.info(f"图像形状: {scene_data.frame.shape}")
            
            # 检查中转API是否可用
            current_client = proxy_gemini_manager.get_current_client()
            if not current_client:
                error_msg = "中转API未配置，请先配置中转API"
                logging.error(error_msg)
                return False, error_msg
            
            # 记录API配置信息
            logging.info(f"使用中转API配置: 端点={current_client.endpoint}, 模型={current_client.model}")
            
            # 转换图像
            try:
                logging.info("开始转换图像...")
                rgb_image = cv2.cvtColor(scene_data.frame, cv2.COLOR_BGR2RGB)
                pil_image = Image.fromarray(rgb_image)
                logging.info(f"图像转换完成，尺寸: {pil_image.size}, 模式: {pil_image.mode}")
            except Exception as img_error:
                error_msg = f"图像转换失败: {str(img_error)}"
                logging.error(error_msg, exc_info=True)
                return False, error_msg
            
            # 获取AI配置
            template = self.template_edit.toPlainText()
            temperature = self.temperature_spin.value()
            
            if not template or not template.strip():
                error_msg = "提示词模板为空，请在「AI配置」标签页设置模板"
                logging.error(error_msg)
                return False, error_msg
            
            logging.info(f"AI配置: 模板长度={len(template)} 字符, 温度={temperature}")
            logging.info(f"请求模板前100字符: {template[:100]}...")
            
            # 记录发送的请求
            logging.info("发送API请求...")
            
            # 使用中转API生成内容
            try:
                prompt_text = current_client.generate_content(
                    prompt=template,
                    image=pil_image,
                    temperature=temperature
                )
            except Exception as api_error:
                error_msg = f"API调用失败: {str(api_error)}"
                logging.error(error_msg, exc_info=True)
                # 检查具体错误类型
                if "401" in str(api_error):
                    error_msg = "API认证失败(401)，请检查API密钥是否正确"
                elif "403" in str(api_error):
                    error_msg = "API访问被拒绝(403)，请检查API权限"
                elif "429" in str(api_error):
                    error_msg = "API请求频率超限(429)，请稍后重试"
                elif "500" in str(api_error):
                    error_msg = "API服务器错误(500)，请联系API提供商"
                elif "timeout" in str(api_error).lower():
                    error_msg = "API请求超时，请检查网络连接"
                elif "connection" in str(api_error).lower():
                    error_msg = "无法连接到API服务器，请检查端点地址和网络"
                return False, error_msg
            
            # 记录API响应
            logging.info(f"API响应长度: {len(prompt_text) if prompt_text else 0} 字符")
            if prompt_text:
                logging.info(f"API响应内容前200字符: {prompt_text[:200]}...")
            else:
                logging.warning("API返回空内容")
            
            if not prompt_text or not prompt_text.strip():
                error_msg = "中转API返回空内容"
                logging.error(error_msg)
                return False, error_msg
            
            logging.info(f"场景 {scene_data.scene_index} 处理成功")
            logging.info("=" * 50)
            return True, prompt_text.strip()
            
        except Exception as e:
            error_msg = f"处理场景时发生未知错误: {str(e)}"
            logging.error(error_msg, exc_info=True)
            return False, error_msg
    
    def _process_with_direct_api(self, scene_data: SceneFrame, account) -> tuple[bool, str]:
        """使用直接API处理场景"""
        try:
            # 使用智能API调用管理器
            from api_call_manager import get_api_call_manager, SmartAPICaller, APIError
            
            call_manager = get_api_call_manager(self.account_pool)
            if not call_manager:
                call_manager = get_api_call_manager(self.account_pool)
            
            smart_caller = SmartAPICaller(call_manager)
            
            # 定义API调用函数
            async def api_call_func(account_info, scene_data, model_name, template, temperature):
                try:
                    # 配置API
                    genai.configure(api_key=account_info.api_key)
                    
                    # 创建模型
                    model = genai.GenerativeModel(
                        model_name=model_name,
                        generation_config=genai.types.GenerationConfig(
                            temperature=temperature,
                        )
                    )
                    
                    # 转换图像
                    rgb_image = cv2.cvtColor(scene_data.frame, cv2.COLOR_BGR2RGB)
                    pil_image = Image.fromarray(rgb_image)
                    
                    # 生成提示词
                    response = model.generate_content([template, pil_image])
                    
                    if not response or not hasattr(response, 'text'):
                        raise APIError("API返回无效响应", "INVALID_RESPONSE")
                    
                    prompt_text = response.text.strip()
                    if not prompt_text:
                        raise APIError("API返回空内容", "EMPTY_RESPONSE")
                    
                    return prompt_text
                    
                except Exception as e:
                    # 处理Google API异常
                    error_message = str(e)
                    
                    # 检查是否是配额超限错误
                    if "ResourceExhausted" in str(type(e).__name__) or "429" in error_message:
                        # 提取重试时间
                        retry_after = 3600  # 默认1小时
                        if "retry in" in error_message.lower():
                            import re
                            match = re.search(r'retry in (\d+(?:\.\d+)?)s', error_message)
                            if match:
                                retry_after = int(float(match.group(1)))
                        
                        raise APIError(f"配额超限: {error_message}", "429", retry_after)
                    
                    # 检查是否是权限错误
                    elif "403" in error_message or "Forbidden" in error_message:
                        raise APIError(f"权限错误: {error_message}", "403")
                    
                    # 检查是否是认证错误
                    elif "401" in error_message or "Unauthorized" in error_message:
                        raise APIError(f"认证错误: {error_message}", "401")
                    
                    # 其他错误
                    else:
                        raise APIError(f"API调用失败: {error_message}", "UNKNOWN")
            
            # 获取AI配置
            model_name = self.model_combo.currentText()
            template = self.template_edit.toPlainText()
            temperature = self.temperature_spin.value()
            
            # 使用智能调用器
            success, message, used_account = asyncio.run(
                smart_caller.call_with_retry(
                    api_call_func, 
                    scene_data, 
                    model_name, 
                    template, 
                    temperature
                )
            )
            
            if not success:
                return False, f"API调用失败: {message}"
            
            prompt_text = message  # 成功时message包含生成的提示词
            
            # 保存首帧图片
            try:
                original_images_dir = Path("original_frames")
                original_images_dir.mkdir(exist_ok=True)
                
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                frame_filename = f"frame_{timestamp}_scene{scene_data.scene_index + 1}.png"
                frame_image_path = str(original_images_dir / frame_filename)
                
                cv2.imwrite(frame_image_path, scene_data.frame)
                logging.info(f"首帧已保存: {frame_image_path}")
            except Exception as save_err:
                logging.error(f"保存首帧失败: {save_err}")
                frame_image_path = None
            
            # 存储结果
            result = {
                'number': scene_data.scene_index + 1,
                'prompt': prompt_text,
                'status': '待处理',
                'image_url': '',
                'error_msg': '',
                'original_image': frame_image_path,
                'reference_images': [],
                'extracted_characters': []
            }
            
            self.batch_results.append(result)
            
            return True, f"场景 {scene_data.scene_index + 1} 生成成功"
            
        except Exception as e:
            error_msg = str(e)
            logging.error(f"处理场景失败: {error_msg}", exc_info=True)
            return False, f"处理失败: {error_msg}"
    
    def _create_batch_progress_dialog(self, total_scenes: int):
        """创建批处理进度对话框"""
        self.batch_progress_dialog = QDialog(self)
        self.batch_progress_dialog.setWindowTitle("🤖 批处理AI提示词生成")
        self.batch_progress_dialog.setModal(False)
        self.batch_progress_dialog.resize(600, 300)
        
        layout = QVBoxLayout(self.batch_progress_dialog)
        layout.setSpacing(15)
        layout.setContentsMargins(20, 20, 20, 20)
        
        # 标题
        title_label = QLabel(f"正在为 {total_scenes} 个场景生成提示词...")
        title_label.setStyleSheet("font-size: 14px; font-weight: bold; color: #333;")
        layout.addWidget(title_label)
        
        # 进度信息
        self.batch_progress_label = QLabel("正在初始化批处理...")
        self.batch_progress_label.setStyleSheet("color: #666; font-size: 12px;")
        layout.addWidget(self.batch_progress_label)
        
        # 进度条
        self.batch_progress_bar = QProgressBar()
        self.batch_progress_bar.setMaximum(total_scenes)
        self.batch_progress_bar.setTextVisible(True)
        self.batch_progress_bar.setFormat("%v / %m (%p%)")
        self.batch_progress_bar.setStyleSheet("""
            QProgressBar {
                border: 2px solid #ddd;
                border-radius: 5px;
                text-align: center;
                height: 25px;
            }
            QProgressBar::chunk {
                background-color: #4CAF50;
                border-radius: 3px;
            }
        """)
        layout.addWidget(self.batch_progress_bar)
        
        # 当前状态
        self.batch_status_label = QLabel("正在初始化批处理...")
        self.batch_status_label.setStyleSheet("color: #999; font-size: 11px; font-style: italic;")
        layout.addWidget(self.batch_status_label)
        
        # 等待时间显示
        self.batch_wait_label = QLabel("")
        self.batch_wait_label.setStyleSheet("color: #ff9800; font-size: 12px; font-weight: bold;")
        layout.addWidget(self.batch_wait_label)
        
        # 账号状态显示区域
        account_status_group = QGroupBox("账号状态")
        account_status_group.setStyleSheet("""
            QGroupBox {
                font-weight: bold;
                border: 2px solid #e0e0e0;
                border-radius: 8px;
                margin: 10px 0px;
                padding-top: 10px;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 5px 0 5px;
            }
        """)
        account_layout = QVBoxLayout(account_status_group)
        
        self.account_status_label = QLabel("正在检查账号状态...")
        self.account_status_label.setStyleSheet("color: #666; margin: 5px; font-size: 11px;")
        account_layout.addWidget(self.account_status_label)
        
        layout.addWidget(account_status_group)
        
        # 取消按钮
        cancel_layout = QHBoxLayout()
        cancel_layout.addStretch()
        self.batch_cancel_button = QPushButton("❌ 取消批处理")
        self.batch_cancel_button.setStyleSheet("""
            QPushButton {
                background-color: #f44336;
                color: white;
                border: none;
                padding: 8px 20px;
                border-radius: 4px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #da190b;
            }
        """)
        self.batch_cancel_button.clicked.connect(self._cancel_batch_processing)
        cancel_layout.addWidget(self.batch_cancel_button)
        cancel_layout.addStretch()
        layout.addLayout(cancel_layout)
        
        self.batch_progress_dialog.show()
    
    def _cancel_batch_processing(self):
        """取消批处理"""
        self.batch_processor.stop_processing()
        if self.batch_progress_dialog:
            self.batch_progress_dialog.close()
        QMessageBox.information(self, "已取消", "批处理已取消")
    
    def _on_task_started(self, task_id: str):
        """任务开始回调"""
        logging.info(f"任务开始: {task_id}")
    
    def _on_task_completed(self, task_id: str, success: bool, message: str):
        """任务完成回调"""
        logging.info(f"任务完成: {task_id}, 成功: {success}, 消息: {message}")
        
        # 更新账号状态显示
        if hasattr(self, 'account_status_label'):
            self._update_account_status_display()
    
    def _on_group_started(self, group_id: str):
        """组开始回调"""
        logging.info(f"批次组开始: {group_id}")
        if self.batch_progress_dialog:
            self.batch_status_label.setText(f"正在处理批次: {group_id}")
            # 强制更新界面
            self.batch_progress_dialog.repaint()
    
    def _on_group_completed(self, group_id: str, success: bool, message: str):
        """组完成回调"""
        logging.info(f"批次组完成: {group_id}, 成功: {success}, 消息: {message}")
        if self.batch_progress_dialog:
            self.batch_status_label.setText(f"批次完成: {message}")
    
    def _on_all_completed(self):
        """所有任务完成回调"""
        logging.info("所有批处理任务完成")
        
        if self.batch_progress_dialog:
            self.batch_progress_dialog.close()
        
        # 导入结果到主程序
        if self.batch_results:
            try:
                self.prompts_generated.emit(self.batch_results)
                QMessageBox.information(
                    self, "批处理完成", 
                    f"成功生成 {len(self.batch_results)} 条提示词！\n将自动导入到主程序"
                )
                self.accept()
            except Exception as e:
                logging.error(f"导入结果失败: {e}", exc_info=True)
                QMessageBox.critical(self, "错误", f"导入结果失败：\n{str(e)}")
        else:
            QMessageBox.warning(self, "提示", "没有成功生成任何提示词")
    
    def _on_progress_updated(self, completed: int, total: int):
        """进度更新回调"""
        if self.batch_progress_dialog:
            self.batch_progress_bar.setValue(completed)
            self.batch_progress_label.setText(f"已完成: {completed}/{total} 个场景")
            
            # 更新账号状态
            self.refresh_account_status()
    
    def _update_wait_time(self):
        """更新等待时间显示"""
        if not self.batch_progress_dialog or not self.batch_wait_timer:
            return
            
        # 获取第一个批次组的计划执行时间
        if hasattr(self.batch_processor, 'batch_groups') and self.batch_processor.batch_groups:
            first_group = self.batch_processor.batch_groups[0]
            if hasattr(first_group, 'scheduled_time') and first_group.scheduled_time:
                from datetime import datetime
                now = datetime.now()
                wait_seconds = (first_group.scheduled_time - now).total_seconds()
                
                if wait_seconds > 0:
                    minutes = int(wait_seconds // 60)
                    seconds = int(wait_seconds % 60)
                    self.batch_wait_label.setText(f"⏰ 第一个批次将在 {minutes:02d}:{seconds:02d} 后开始执行")
                else:
                    self.batch_wait_label.setText("🚀 正在执行第一个批次...")
                    # 停止定时器
                    self.batch_wait_timer.stop()
                    self.batch_wait_timer = None
    
    def generate_prompts_with_ai(self, api_key: str, scenes: List[SceneFrame]):
        """使用AI生成提示词"""
        try:
            logging.info("=== 进入 generate_prompts_with_ai ===")
            logging.info(f"场景数量: {len(scenes)}")
            logging.info(f"API Key长度: {len(api_key)}")
            
            # 验证场景数据
            for i, scene in enumerate(scenes):
                try:
                    logging.info(f"验证场景 {i+1}: scene_index={scene.scene_index}, "
                               f"frame_number={scene.frame_number}, "
                               f"frame shape={scene.frame.shape if hasattr(scene.frame, 'shape') else 'unknown'}")
                except Exception as e:
                    logging.error(f"验证场景 {i+1} 失败: {e}", exc_info=True)
            
            # 配置API
            logging.info("开始配置Google AI API")
            genai.configure(api_key=api_key)
            logging.info("API配置成功")
            
            model_name = self.model_combo.currentText()
            template = self.template_edit.toPlainText()
            temperature = self.temperature_spin.value()
            
            logging.info(f"AI参数 - 模型: {model_name}, 温度: {temperature}")
            logging.info(f"提示词模板长度: {len(template)} 字符")
            
        except Exception as e:
            logging.error(f"配置AI失败: {e}", exc_info=True)
            QMessageBox.critical(self, "错误", f"配置AI时出错：\n{str(e)}\n\n请检查API Key是否正确")
            return
        
        # 创建增强的进度对话框
        logging.info("创建进度对话框")
        progress_dialog = QDialog(self)
        progress_dialog.setWindowTitle("🤖 AI提示词生成中")
        progress_dialog.setModal(True)
        progress_dialog.resize(600, 220)
        
        layout = QVBoxLayout(progress_dialog)
        layout.setSpacing(15)
        layout.setContentsMargins(20, 20, 20, 20)
        
        # 主标题
        title_label = QLabel(f"正在为 {len(scenes)} 个场景生成提示词...")
        title_label.setStyleSheet("font-size: 14px; font-weight: bold; color: #333;")
        layout.addWidget(title_label)
        
        # 当前进度信息
        progress_label = QLabel("正在初始化AI模型...")
        progress_label.setStyleSheet("color: #666; font-size: 12px;")
        layout.addWidget(progress_label)
        
        # 进度条
        progress_bar = QProgressBar()
        progress_bar.setMaximum(len(scenes))
        progress_bar.setTextVisible(True)
        progress_bar.setFormat("%v / %m (%p%)")
        progress_bar.setStyleSheet("""
            QProgressBar {
                border: 2px solid #ddd;
                border-radius: 5px;
                text-align: center;
                height: 25px;
            }
            QProgressBar::chunk {
                background-color: #4CAF50;
                border-radius: 3px;
            }
        """)
        layout.addWidget(progress_bar)
        
        # 预计剩余时间
        time_label = QLabel("预计剩余时间: 计算中...")
        time_label.setStyleSheet("color: #999; font-size: 11px; font-style: italic;")
        layout.addWidget(time_label)
        
        # 统计信息
        stats_label = QLabel("")
        stats_label.setStyleSheet("color: #888; font-size: 11px; padding: 8px; background-color: #f5f5f5; border-radius: 4px;")
        stats_label.setVisible(False)
        layout.addWidget(stats_label)
        
        # 按钮布局
        button_layout = QHBoxLayout()
        button_layout.addStretch()
        cancel_button = QPushButton("❌ 取消生成")
        cancel_button.setStyleSheet("""
            QPushButton {
                background-color: #f44336;
                color: white;
                border: none;
                padding: 8px 20px;
                border-radius: 4px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #da190b;
            }
        """)
        button_layout.addWidget(cancel_button)
        button_layout.addStretch()
        layout.addLayout(button_layout)
        
        logging.info("显示进度对话框")
        progress_dialog.show()
        QApplication.processEvents()
        logging.info("进度对话框已显示")
        
        # 生成提示词
        prompts = []
        cancelled = False
        start_time = None
        scene_times = []  # 记录每个场景的处理时间
        
        def on_cancel():
            nonlocal cancelled
            if not cancelled:
                cancelled = True
                cancel_button.setEnabled(False)
                cancel_button.setText("⏳ 正在取消...")
                progress_label.setText("正在安全取消，请稍候...")
                QApplication.processEvents()
        
        cancel_button.clicked.connect(on_cancel)
        
        try:
            model = genai.GenerativeModel(
                model_name=model_name,
                generation_config=genai.types.GenerationConfig(
                    temperature=temperature,
                )
            )
            
            # 导入time模块（如果还没有）
            import time
            
            for i, scene in enumerate(scenes):
                if cancelled:
                    logging.info(f"用户取消，已处理 {i}/{len(scenes)} 个场景")
                    break
                
                # 记录开始时间
                scene_start_time = time.time()
                if start_time is None:
                    start_time = scene_start_time
                
                # 更新进度信息
                progress_label.setText(f"🔄 正在处理场景 {i+1}/{len(scenes)} (时间戳: {scene.timestamp:.2f}秒)...")
                progress_bar.setValue(i)
                
                # 计算并显示预计剩余时间
                if i > 0 and scene_times:
                    avg_time = sum(scene_times) / len(scene_times)
                    remaining_scenes = len(scenes) - i
                    estimated_seconds = avg_time * remaining_scenes
                    
                    if estimated_seconds < 60:
                        time_str = f"{estimated_seconds:.0f}秒"
                    else:
                        minutes = int(estimated_seconds / 60)
                        seconds = int(estimated_seconds % 60)
                        time_str = f"{minutes}分{seconds}秒"
                    
                    time_label.setText(f"⏱️ 预计剩余时间: {time_str} (平均 {avg_time:.1f}秒/场景)")
                    
                    # 显示统计信息
                    elapsed_time = time.time() - start_time
                    stats_text = f"已用时: {elapsed_time/60:.1f}分钟 | 已完成: {i}/{len(scenes)} | 成功率: 100%"
                    stats_label.setText(stats_text)
                    stats_label.setVisible(True)
                
                QApplication.processEvents()
                
                try:
                    # 将OpenCV图像转换为PIL图像
                    try:
                        rgb_image = cv2.cvtColor(scene.frame, cv2.COLOR_BGR2RGB)
                        pil_image = Image.fromarray(rgb_image)
                    except Exception as img_err:
                        raise Exception(f"图像转换失败: {str(img_err)}")
                    
                    # 生成提示词
                    try:
                        response = model.generate_content([template, pil_image])
                        # 检查响应是否有效
                        if not response or not hasattr(response, 'text'):
                            raise Exception("API返回无效响应")
                        prompt_text = response.text.strip()
                        if not prompt_text:
                            raise Exception("API返回空内容")
                    except Exception as api_err:
                        error_msg = str(api_err)
                        if "429" in error_msg and "quota" in error_msg.lower():
                            # API配额限制错误
                            raise Exception(f"API配额超限：\n\n{error_msg}\n\n解决方案：\n1. 等待15秒后重试\n2. 一次只处理1-2个场景\n3. 考虑升级到付费版")
                        else:
                            raise Exception(f"AI生成失败: {error_msg}")
                    
                    # 保存首帧图片到本地
                    frame_image_path = None
                    try:
                        # 创建原始图片保存目录
                        original_images_dir = Path("original_frames")
                        original_images_dir.mkdir(exist_ok=True)
                        
                        # 生成文件名（使用时间戳确保唯一性）
                        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                        frame_filename = f"frame_{timestamp}_scene{i+1}.png"
                        frame_image_path = str(original_images_dir / frame_filename)
                        
                        # 保存图片
                        cv2.imwrite(frame_image_path, scene.frame)
                        logging.info(f"首帧已保存: {frame_image_path}")
                    except Exception as save_err:
                        logging.error(f"保存首帧失败: {save_err}", exc_info=True)
                        frame_image_path = None
                    
                    prompts.append({
                        'number': i + 1,
                        'prompt': prompt_text,
                        'status': '待处理',
                        'image_url': '',
                        'error_msg': '',
                        'original_image': frame_image_path,  # 添加原始图片路径
                        'reference_images': [],  # 参考图列表（待实现）
                        'extracted_characters': []  # 提取的角色名（待实现）
                    })
                    
                    # 记录处理时间
                    scene_end_time = time.time()
                    scene_duration = scene_end_time - scene_start_time
                    scene_times.append(scene_duration)
                    
                    logging.info(f"场景 {i+1} 生成成功 (耗时: {scene_duration:.2f}秒)")
                    
                except Exception as e:
                    error_msg = str(e)
                    logging.error(f"场景 {i+1} 生成失败: {error_msg}", exc_info=True)
                    
                    # 即使生成失败也尝试保存首帧
                    frame_image_path = None
                    try:
                        original_images_dir = Path("original_frames")
                        original_images_dir.mkdir(exist_ok=True)
                        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                        frame_filename = f"frame_{timestamp}_scene{i+1}_error.png"
                        frame_image_path = str(original_images_dir / frame_filename)
                        cv2.imwrite(frame_image_path, scene.frame)
                        logging.info(f"失败场景首帧已保存: {frame_image_path}")
                    except Exception as save_err:
                        logging.error(f"保存失败场景首帧失败: {save_err}", exc_info=True)
                    
                    prompts.append({
                        'number': i + 1,
                        'prompt': f"[生成失败] 场景 {scene.scene_index + 1}: {error_msg[:50]}",
                        'status': '待处理',
                        'image_url': '',
                        'error_msg': error_msg,
                        'original_image': frame_image_path,
                        'reference_images': [],
                        'extracted_characters': []
                    })
            
            progress_bar.setValue(len(scenes))
            
            # 显示最终统计
            if start_time:
                total_time = time.time() - start_time
                avg_time = total_time / len(prompts) if prompts else 0
                progress_label.setText(f"✅ 完成！共处理 {len(prompts)} 个场景")
                time_label.setText(f"🎉 总用时: {total_time/60:.1f}分钟 (平均 {avg_time:.1f}秒/场景)")
                stats_label.setText(f"✨ 全部完成！成功生成 {len(prompts)}/{len(scenes)} 个提示词")
                stats_label.setStyleSheet("color: #2e7d32; font-size: 12px; padding: 8px; background-color: #e8f5e9; border-radius: 4px; font-weight: bold;")
            else:
                progress_label.setText("✅ 完成！")
            
            # 修改取消按钮为关闭按钮
            cancel_button.setText("✅ 关闭")
            cancel_button.setStyleSheet("""
                QPushButton {
                    background-color: #4CAF50;
                    color: white;
                    border: none;
                    padding: 8px 20px;
                    border-radius: 4px;
                    font-weight: bold;
                }
                QPushButton:hover {
                    background-color: #45a049;
                }
            """)
            cancel_button.clicked.disconnect()
            cancel_button.clicked.connect(progress_dialog.close)
            QApplication.processEvents()
            
            # 等待1秒让用户看到完成信息
            QTimer.singleShot(1500, progress_dialog.close)
            
        except Exception as e:
            error_msg = str(e)
            logging.error(f"生成提示词总体失败: {error_msg}", exc_info=True)
            try:
                progress_dialog.close()
            except:
                pass
            QMessageBox.critical(self, "错误", f"生成提示词时出错：\n{error_msg}")
            return
        
        # 安全关闭进度对话框
        try:
            progress_dialog.close()
        except Exception as e:
            logging.error(f"关闭进度对话框失败: {e}")
        
        # 确保进度对话框完全关闭
        QApplication.processEvents()
        
        if cancelled:
            QMessageBox.information(self, "已取消", "提示词生成已取消")
            return
        
        if prompts:
            # 先保存设置
            try:
                self.save_settings()
                logging.info(f"配置已保存，生成了 {len(prompts)} 条提示词")
            except Exception as e:
                logging.error(f"保存设置失败: {e}", exc_info=True)
            
            # 发送信号
            try:
                self.prompts_generated.emit(prompts)
            except Exception as e:
                logging.error(f"发送信号失败: {e}", exc_info=True)
                QMessageBox.critical(self, "错误", f"导入提示词失败：\n{str(e)}")
                return
            
            # 显示完成消息
            QMessageBox.information(self, "完成", f"成功生成 {len(prompts)} 条提示词！\n将自动导入到主程序")
            
            # 延迟关闭对话框，确保消息框已关闭
            QApplication.processEvents()
            self.accept()
        else:
            QMessageBox.warning(self, "提示", "没有成功生成任何提示词")
    
    def load_settings(self):
        """加载设置"""
        # 从父窗口或配置文件加载设置
        parent = self.parent()
        if parent and hasattr(parent, 'config'):
            config = parent.config
            if 'google_api_key' in config:
                self.google_api_input.setText(config['google_api_key'])
            if 'video_scene_threshold' in config:
                self.threshold_spin.setValue(config['video_scene_threshold'])
            if 'video_min_scene_length' in config:
                self.min_scene_spin.setValue(config['video_min_scene_length'])
            if 'video_prompt_template' in config:
                self.template_edit.setPlainText(config['video_prompt_template'])
            if 'video_ai_model' in config:
                self.model_combo.setCurrentText(config['video_ai_model'])
            if 'video_ai_temperature' in config:
                self.temperature_spin.setValue(config['video_ai_temperature'])
            if 'video_interval' in config:
                self.interval_spin.setValue(config['video_interval'])
    
    def save_settings(self):
        """保存设置到父窗口"""
        try:
            parent = self.parent()
            if parent:
                # 获取所有配置值
                api_key = self.google_api_input.text().strip()
                scene_threshold = self.threshold_spin.value()
                min_scene_length = self.min_scene_spin.value()
                prompt_template = self.template_edit.toPlainText()
                ai_model = self.model_combo.currentText()
                ai_temperature = self.temperature_spin.value()
                interval = self.interval_spin.value()
                
                # 设置到父窗口
                parent.google_api_key = api_key
                parent.video_scene_threshold = scene_threshold
                parent.video_min_scene_length = min_scene_length
                parent.video_prompt_template = prompt_template
                parent.video_ai_model = ai_model
                parent.video_ai_temperature = ai_temperature
                parent.video_interval = interval
                
                logging.info(f"视频处理设置已更新到父窗口:")
                logging.info(f"  - API Key: {'已设置' if api_key else '未设置'} ({len(api_key)} 字符)")
                logging.info(f"  - 场景阈值: {scene_threshold}")
                logging.info(f"  - 最小场景长度: {min_scene_length}")
                logging.info(f"  - AI模型: {ai_model}")
                logging.info(f"  - 温度: {ai_temperature}")
                logging.info(f"  - 采样间隔: {interval}")
                
                # 保存配置到文件
                if hasattr(parent, 'save_config'):
                    parent.save_config()
                    logging.info("配置已保存到config.json")
                else:
                    logging.warning("父窗口没有save_config方法")
            else:
                logging.warning("没有找到父窗口，配置未保存")
            
            settings = {
                'google_api_key': self.google_api_input.text().strip(),
                'video_scene_threshold': self.threshold_spin.value(),
                'video_min_scene_length': self.min_scene_spin.value(),
                'video_prompt_template': self.template_edit.toPlainText(),
                'video_ai_model': self.model_combo.currentText(),
                'video_ai_temperature': self.temperature_spin.value(),
                'video_interval': self.interval_spin.value()
            }
            return settings
        except Exception as e:
            logging.error(f"save_settings失败: {e}", exc_info=True)
            raise
    
    def closeEvent(self, event):
        """关闭对话框时保存设置"""
        self.save_settings()
        super().closeEvent(event)

    def _test_account_api_key(self, api_key: str) -> tuple[bool, str]:
        """测试账号API Key是否有效，返回状态和消息"""
        logging.info(f"正在测试API Key: {api_key}")  # 打印完整的API Key
        
        try:
            import google.generativeai as genai
            
            # 配置API
            genai.configure(api_key=api_key)
            model = genai.GenerativeModel('models/gemini-2.5-pro')
            
            # 简单的同步测试
            try:
                response = model.generate_content("Hello")
                if response.text and len(response.text.strip()) > 0:
                    logging.info(f"API Key {api_key[:10]}... 测试成功。")
                    return True, "账号正常使用"
                else:
                    logging.warning(f"API Key {api_key[:10]}... 测试失败: 响应无文本内容。")
                    return False, "API响应无文本内容"
            except Exception as e:
                error_message = str(e)
                logging.error(f"API Key {api_key[:10]}... 测试失败: {error_message}")
                
                # 根据错误类型返回具体信息
                if "401" in error_message or "Unauthorized" in error_message:
                    return False, "API Key无效或未授权 (401)"
                elif "403" in error_message or "Forbidden" in error_message:
                    return False, "API Key无权限或配额不足 (403)"
                elif "429" in error_message or "Quota exceeded" in error_message:
                    return False, "API Key达到速率限制 (429)"
                elif "404" in error_message or "not found" in error_message:
                    return False, "模型未找到或API端点错误 (404)"
                else:
                    return False, f"API测试失败: {error_message}"
                
        except Exception as e:
            error_message = str(e)
            logging.error(f"账号检测失败: {error_message}")
            return False, f"账号检测失败: {error_message}"
    
    def _edit_account(self, account_name: str):
        """编辑账号信息"""
        from PyQt6.QtWidgets import QInputDialog
        
        # 找到要编辑的账号
        account = None
        for acc in self.account_pool.accounts:
            if acc.name == account_name:
                account = acc
                break
        
        if not account:
            QMessageBox.warning(self, "错误", "找不到指定的账号！")
            return
        
        # 获取新名称
        new_name, ok1 = QInputDialog.getText(
            self, "编辑账号", "请输入新的账号名称:", 
            text=account.name
        )
        if not ok1 or not new_name.strip():
            return
        
        # 获取新API Key
        new_api_key, ok2 = QInputDialog.getText(
            self, "编辑账号", "请输入新的API Key:", 
            QLineEdit.EchoMode.Password,
            text=account.api_key
        )
        if not ok2 or not new_api_key.strip():
            return
        
        # 直接更新账号信息，不进行API检测
        account.name = new_name.strip()
        account.api_key = new_api_key.strip()
        account.is_active = True
        account.error_count = 0
        account.is_tested = True  # 标记为已检测，可直接使用
        
        # 保存账号信息
        self.account_pool.save_accounts()
        
        QMessageBox.information(self, "成功", f"账号 {new_name} 更新成功！\n✅ 账号信息已保存，可直接使用。\n💡 如需验证账号，可点击测试按钮。")
        self.refresh_account_list()
        self.refresh_account_status()
    
    def _test_account(self, account_name: str):
        """测试指定账号"""
        # 找到要测试的账号
        account = None
        for acc in self.account_pool.accounts:
            if acc.name == account_name:
                account = acc
                break
        
        if not account:
            QMessageBox.warning(self, "错误", "找不到指定的账号！")
            return
        
        # 显示测试进度
        QMessageBox.information(self, "测试中", f"正在测试账号 {account_name}...")
        
        # 测试API Key
        is_valid, message = self._test_account_api_key(account.api_key)
        if is_valid:
            QMessageBox.information(self, "测试成功", f"账号 {account_name} 测试通过！\n✅ API Key有效，可以正常使用。\n状态: {message}")
            # 重置错误计数
            account.error_count = 0
            account.is_active = True
        else:
            QMessageBox.warning(self, "测试失败", f"账号 {account_name} 测试失败！\n❌ API Key无效或无法连接。\n具体原因: {message}")
            # 增加错误计数
            account.error_count += 1
            if account.error_count >= account.max_errors:
                account.is_active = False
        
        # 标记为已检测
        account.is_tested = True
        
        self.refresh_account_list()
        self.refresh_account_status()
        
        # 更新详情显示
        current_item = self.account_list.currentItem()
        if current_item and current_item.data(Qt.ItemDataRole.UserRole):
            self.update_account_details(account)
    
    def _get_selected_scenes(self):
        """获取选中的场景"""
        try:
            logging.info(f"开始获取选中场景，scene_widgets数量: {len(self.scene_widgets)}")
            selected_scenes = []
            for i, widget in enumerate(self.scene_widgets):
                try:
                    if widget.selected:
                        logging.info(f"  场景 {i+1}: 已选中")
                        selected_scenes.append(widget.scene_frame)
                    else:
                        logging.info(f"  场景 {i+1}: 未选中")
                except Exception as e:
                    logging.error(f"  处理场景widget {i+1} 失败: {e}", exc_info=True)
                    continue
            
            logging.info(f"共选中 {len(selected_scenes)} 个场景")
            
            if not selected_scenes:
                logging.warning("没有选中任何场景")
                QMessageBox.warning(self, "提示", "请至少选择一个场景")
                self.tab_widget.setCurrentIndex(1)
                return None
                
            return selected_scenes
            
        except Exception as e:
            logging.error(f"获取选中场景失败: {e}", exc_info=True)
            QMessageBox.critical(self, "错误", f"获取选中场景失败：\n{str(e)}")
            return None
    
    def _start_proxy_batch_generation(self, selected_scenes):
        """开始中转API批量生成 - 支持批量大小、请求间隔和重试"""
        try:
            # 获取批量处理配置
            batch_size = self.batch_size_spin.value() if hasattr(self, 'batch_size_spin') else 25
            request_interval = self.request_interval_spin.value() if hasattr(self, 'request_interval_spin') else 1
            max_retries = self.max_retries_spin.value() if hasattr(self, 'max_retries_spin') else 2
            error_handling = self.error_handling_combo.currentData() if hasattr(self, 'error_handling_combo') else 'continue'
            
            # 创建进度对话框
            progress_dialog = QProgressDialog("正在生成提示词...", "取消", 0, len(selected_scenes), self)
            progress_dialog.setWindowTitle("中转API批量生成")
            progress_dialog.setWindowModality(Qt.WindowModality.WindowModal)
            progress_dialog.setMinimumDuration(0)
            progress_dialog.show()
            
            # 获取AI配置
            template = self.template_edit.toPlainText()
            temperature = self.temperature_spin.value()
            
            # 记录批量生成开始
            logging.info("=" * 60)
            logging.info("开始中转API批量生成（增强版）")
            logging.info(f"处理场景数量: {len(selected_scenes)}")
            logging.info(f"批量大小: {batch_size}")
            logging.info(f"请求间隔: {request_interval}秒")
            logging.info(f"最大重试: {max_retries}次")
            logging.info(f"容错模式: {error_handling}")
            logging.info(f"提示词模板: {template[:100]}...")
            logging.info(f"温度参数: {temperature}")
            logging.info("=" * 60)
            
            # 批量处理所有场景
            results = []
            success_count = 0
            fail_count = 0
            skipped_count = 0
            
            import time
            
            for i, scene_data in enumerate(selected_scenes):
                retry_count = 0
                scene_success = False
                last_error = None
                
                # 重试循环
                while retry_count <= max_retries and not scene_success:
                    try:
                        # 更新进度
                        progress_text = f"正在处理场景 {i+1}/{len(selected_scenes)}..."
                        if retry_count > 0:
                            progress_text += f" (重试 {retry_count}/{max_retries})"
                        progress_text += f"\n成功: {success_count} | 失败: {fail_count}"
                        
                        progress_dialog.setValue(i)
                        progress_dialog.setLabelText(progress_text)
                        QApplication.processEvents()
                        
                        # 检查是否取消
                        if progress_dialog.wasCanceled():
                            logging.info("用户取消了中转API批量生成")
                            skipped_count = len(selected_scenes) - i
                            break
                        
                        # 记录场景处理开始
                        if retry_count == 0:
                            logging.info(f"📸 开始处理场景 {i+1}/{len(selected_scenes)} (Index: {scene_data.scene_index})")
                        else:
                            logging.info(f"🔄 重试场景 {i+1} (第{retry_count}次重试)")
                        
                        # 处理单个场景
                        success, result = self._process_with_proxy_api(scene_data)
                        
                        if success:
                            results.append((scene_data, result))
                            success_count += 1
                            scene_success = True
                            logging.info(f"✅ 场景 {i+1} 处理成功，生成提示词长度: {len(result)} 字符")
                            logging.info(f"   提示词预览: {result[:100]}...")
                            
                            # 请求间隔（成功后才等待）
                            if request_interval > 0 and i < len(selected_scenes) - 1:
                                logging.info(f"⏰ 等待 {request_interval} 秒...")
                                time.sleep(request_interval)
                        else:
                            last_error = result
                            retry_count += 1
                            if retry_count <= max_retries:
                                logging.warning(f"⚠️ 场景 {i+1} 处理失败: {result}")
                                logging.info(f"   将在1秒后进行第{retry_count}次重试...")
                                time.sleep(1)  # 重试前等待1秒
                            else:
                                fail_count += 1
                                logging.error(f"❌ 场景 {i+1} 处理失败（已达最大重试次数）: {result}")
                        
                    except Exception as e:
                        last_error = str(e)
                        retry_count += 1
                        if retry_count <= max_retries:
                            logging.error(f"⚠️ 处理场景 {i+1} 时发生异常: {e}")
                            logging.info(f"   将在1秒后进行第{retry_count}次重试...")
                            time.sleep(1)
                        else:
                            fail_count += 1
                            logging.error(f"❌ 处理场景 {i+1} 时发生异常（已达最大重试次数）: {e}", exc_info=True)
                
                # 检查容错模式
                if not scene_success and error_handling == 'stop':
                    logging.warning(f"⛔ 容错模式为'停止批次'，停止处理剩余场景")
                    skipped_count = len(selected_scenes) - i - 1
                    QMessageBox.warning(
                        self, "批量生成中断",
                        f"场景 {i+1} 处理失败，已停止批量生成\n\n"
                        f"失败原因: {last_error}\n\n"
                        f"已成功处理: {success_count} 个场景\n"
                        f"剩余未处理: {skipped_count} 个场景"
                    )
                    break
                
                # 检查是否用户取消
                if progress_dialog.wasCanceled():
                    break
            
            # 关闭进度对话框
            progress_dialog.close()
            
            # 记录最终统计
            logging.info("=" * 60)
            logging.info("中转API批量生成完成")
            logging.info(f"📊 最终统计：")
            logging.info(f"   ✅ 成功: {success_count}")
            logging.info(f"   ❌ 失败: {fail_count}")
            logging.info(f"   ⏭️ 跳过: {skipped_count}")
            logging.info(f"   📋 总计: {len(selected_scenes)}")
            logging.info("=" * 60)
            
            # 显示结果
            if success_count > 0:
                # 导入到主程序
                self._import_results_to_main_program(results)
                
                # 构建结果消息
                result_msg = f"✅ 中转API批量生成完成！\n\n📊 处理结果：\n"
                result_msg += f"• 成功：{success_count} 个场景\n"
                result_msg += f"• 失败：{fail_count} 个场景\n"
                if skipped_count > 0:
                    result_msg += f"• 跳过：{skipped_count} 个场景\n"
                result_msg += f"• 总计：{len(selected_scenes)} 个场景\n\n"
                result_msg += f"🎉 提示词已自动导入到主程序！"
                
                # 显示成功信息
                QMessageBox.information(self, "批量生成完成", result_msg)
            else:
                # 构建失败消息
                fail_msg = f"❌ 所有场景处理失败！\n\n📊 处理结果：\n"
                fail_msg += f"• 成功：{success_count} 个场景\n"
                fail_msg += f"• 失败：{fail_count} 个场景\n"
                if skipped_count > 0:
                    fail_msg += f"• 跳过：{skipped_count} 个场景\n"
                fail_msg += f"\n请检查中转API配置和网络连接"
                
                QMessageBox.warning(self, "批量生成失败", fail_msg)
                
        except Exception as e:
            logging.error(f"中转API批量生成失败: {e}", exc_info=True)
            QMessageBox.critical(self, "错误", f"中转API批量生成失败：\n{str(e)}")
    
    def _import_results_to_main_program(self, results):
        """完全通过信号导入结果到主程序 - 移除所有引用检查"""
        try:
            logging.info("=" * 60)
            logging.info("🚀 开始导入结果到主程序 - 纯信号方式")
            logging.info(f"结果数量: {len(results) if results else 0}")
            logging.info("=" * 60)
            
            if not results:
                logging.warning("没有结果需要导入")
                QMessageBox.warning(self, "提示", "没有选中任何场景")
                return
            
            # 验证信号连接状态
            receiver_count = self.receivers(self.prompts_generated)
            logging.info(f"📡 信号连接状态: prompts_generated -> {receiver_count} 个接收器")
            
            if receiver_count == 0:
                logging.error("❌ 信号没有连接任何接收器")
                QMessageBox.critical(
                    self, 
                    "连接错误", 
                    "无法连接到主程序！\n\n请确保主程序已正确初始化信号连接。"
                )
                return
            
            # 构建与主界面表格匹配的数据格式
            logging.info("📋 开始构建数据格式...")
            prompts_data = []
            
            for i, (scene_data, prompt_text) in enumerate(results):
                try:
                    logging.info(f"处理场景 {i+1}/{len(results)} (索引: {getattr(scene_data, 'scene_index', i)})")
                    
                    # 保存场景图片
                    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                    image_filename = f"G{i+1}_{timestamp}.png"
                    image_path = Path("original_frames") / image_filename
                    Path("original_frames").mkdir(exist_ok=True)
                    
                    if hasattr(scene_data, 'frame') and scene_data.frame is not None:
                        cv2.imwrite(str(image_path), scene_data.frame)
                        logging.info(f"✅ 场景图片已保存: {image_path}")
                    else:
                        logging.warning(f"⚠️ 场景 {i+1} 没有frame数据")
                        image_path = ""
                    
                    # 构建数据格式（匹配主界面7列表格）
                    prompt_data = {
                        'group_number': f"G{i+1}",           # 列0: 组编号
                        'original_image': str(image_path),   # 列1: 原始图片
                        'prompt': prompt_text,               # 列2: 首帧提示词
                        'video_prompt': "",                  # 列3: 视频提示词（留空）
                        'reference_images': [],              # 列4: 参考图
                        'api': "",                          # 列5: API
                        'quantity': 1                       # 列6: 数量
                    }
                    
                    prompts_data.append(prompt_data)
                    logging.info(f"✅ 场景 {i+1} 数据准备完成")
                    logging.info(f"   - 组号: {prompt_data['group_number']}")
                    logging.info(f"   - 图片: {prompt_data['original_image']}")
                    logging.info(f"   - 提示词: {prompt_text[:50]}...")
                    
                except Exception as e:
                    logging.error(f"❌ 场景 {i+1} 处理失败: {e}", exc_info=True)
                    continue
            
            if not prompts_data:
                logging.warning("⚠️ 没有成功处理任何场景数据")
                QMessageBox.warning(self, "失败", "没有成功处理任何场景数据")
                return
            
            # 直接发射信号
            logging.info("=" * 60)
            logging.info(f"📤 准备发送数据到主程序")
            logging.info(f"   - 数据条数: {len(prompts_data)}")
            logging.info(f"   - 接收器数: {receiver_count}")
            logging.info("=" * 60)
            
            self.prompts_generated.emit(prompts_data)
            
            logging.info("✅ 信号发射完成")
            logging.info(f"⏰ 完成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
            
            # 显示成功消息
            QMessageBox.information(
                self, 
                "导入成功", 
                f"✅ 成功发送 {len(prompts_data)} 个场景数据到主程序！\n\n"
                f"📊 数据格式：\n"
                f"  • 原始图片：视频场景截图\n"
                f"  • 首帧提示词：AI生成的描述\n"
                f"  • 视频提示词：留空（可后续填写）\n\n"
                f"💡 请在主界面查看导入结果"
            )
            
            # 关闭对话框
            self.accept()
            
        except Exception as e:
            logging.error(f"❌ 导入失败: {e}", exc_info=True)
            QMessageBox.critical(self, "错误", f"导入失败：\n{str(e)}")


    def load_template_config(self):
        """加载提示词模板配置"""
        try:
            config_file = "video_template_config.json"
            if os.path.exists(config_file):
                with open(config_file, 'r', encoding='utf-8') as f:
                    config = json.load(f)
                    if 'template' in config:
                        self.template_edit.setPlainText(config['template'])
                    else:
                        self.load_default_template()
            else:
                self.load_default_template()
        except Exception as e:
            logging.error(f"加载模板配置失败: {e}")
            self.load_default_template()
    
    def load_default_template(self):
        """加载默认模板"""
        default_template = """请分析这张图片，并按照以下格式生成详细的图片描述提示词：

[主体]
角色：（描述画面中的主要人物或物体）
表情：（描述表情状态）
动作：（详细描述正在进行的动作）

[环境]
（描述场景环境）

[时间]
（白天/夜晚等）

[天气]
（天气状况）

[视角]
（平视/仰视/俯视等）

[景别]
（全景/中景/近景/特写）

请用简洁准确的语言描述，不要添加多余的修饰。"""
        self.template_edit.setPlainText(default_template)
    
    def save_template_config(self):
        """保存提示词模板配置"""
        try:
            config = {
                'template': self.template_edit.toPlainText(),
                'last_saved': datetime.now().isoformat()
            }
            
            with open("video_template_config.json", 'w', encoding='utf-8') as f:
                json.dump(config, f, ensure_ascii=False, indent=2)
            
            QMessageBox.information(self, "成功", "提示词模板已保存！")
            logging.info("提示词模板配置已保存")
            
        except Exception as e:
            logging.error(f"保存模板配置失败: {e}")
            QMessageBox.critical(self, "错误", f"保存模板配置失败：\n{str(e)}")
    
    def load_api_config(self):
        """加载API配置 - 增强中转API自动加载"""
        try:
            # 1. 加载中转API配置（从proxy_gemini_config.json）
            proxy_config_file = "proxy_gemini_config.json"
            if os.path.exists(proxy_config_file):
                try:
                    with open(proxy_config_file, 'r', encoding='utf-8') as f:
                        proxy_config = json.load(f)
                    
                    # 恢复中转API配置到全局管理器（修正键名：configs而不是clients）
                    if 'configs' in proxy_config and proxy_config['configs']:
                        for client_name, client_config in proxy_config['configs'].items():
                            try:
                                # 使用配置中的名称（键）而不是配置内容中的name
                                # skip_test=True 跳过连接测试，直接加载配置
                                proxy_gemini_manager.add_api_client(
                                    client_name,
                                    client_config.get('api_key', ''),
                                    client_config.get('endpoint', ''),
                                    client_config.get('model', 'gemini-2.5-pro'),
                                    skip_test=True
                                )
                                logging.info(f"✅ 中转API配置已自动加载: {client_name}")
                            except Exception as e:
                                logging.error(f"加载中转API客户端失败: {e}")
                        
                        # 设置当前客户端
                        if 'current' in proxy_config and proxy_config['current']:
                            proxy_gemini_manager.set_current_client(proxy_config['current'])
                            logging.info(f"✅ 中转API当前客户端已设置: {proxy_config['current']}")
                    
                    logging.info("✅ 中转API配置自动加载完成")
                    
                    # 标记需要更新状态显示
                    self._proxy_config_loaded = True
                    
                except Exception as e:
                    logging.error(f"加载中转API配置失败: {e}", exc_info=True)
            else:
                logging.info("ℹ️ 中转API配置文件不存在，将使用默认配置")
                self._proxy_config_loaded = False
            
            # 2. 加载视频处理特定的API配置
            config_file = "video_api_config.json"
            if os.path.exists(config_file):
                with open(config_file, 'r', encoding='utf-8') as f:
                    config = json.load(f)
                    
                    # 加载API类型选择（延迟到UI创建后）
                    self._pending_api_type = config.get('api_type', 'direct')
                    
                    # 加载直接API配置（延迟到UI创建后）
                    self._pending_direct_config = config.get('direct_api', {})
                    
                    # 加载温度设置（延迟到UI创建后）
                    self._pending_temperature = config.get('temperature', 0.4)
                    
                    # 加载批量处理设置（延迟到UI创建后）
                    self._pending_batch_size = config.get('batch_size', 25)
                    self._pending_request_interval = config.get('request_interval', 1)
                    self._pending_max_retries = config.get('max_retries', 2)
                    self._pending_error_handling = config.get('error_handling', 'continue')
                    
                    logging.info("✅ 视频API配置加载完成")
            else:
                # 如果配置文件不存在，检查是否有中转API配置
                self._pending_api_type = 'proxy' if proxy_gemini_manager.get_current_client() else 'direct'
                self._pending_direct_config = {}
                self._pending_temperature = 0.4
                self._pending_batch_size = 25
                self._pending_request_interval = 1
                self._pending_max_retries = 2
                self._pending_error_handling = 'continue'
                        
        except Exception as e:
            logging.error(f"加载API配置失败: {e}", exc_info=True)
            self._pending_api_type = 'direct'
            self._pending_direct_config = {}
            self._pending_temperature = 0.4
    
    def save_api_config(self):
        """保存API配置（包括直接API和中转API）"""
        try:
            config = {}
            
            # 保存API类型选择
            if hasattr(self, 'api_type_combo'):
                config['api_type'] = self.api_type_combo.currentData()
            
            # 保存直接API配置（如果控件存在）
            if hasattr(self, 'google_api_input') and hasattr(self, 'model_combo'):
                config['direct_api'] = {
                    'api_key': self.google_api_input.text().strip(),
                    'model': self.model_combo.currentText()
                }
            
            # 保存中转API配置（从全局管理器获取）
            current_client = proxy_gemini_manager.get_current_client()
            if current_client:
                config['proxy_api'] = {
                    'endpoint': current_client.endpoint,
                    'model': current_client.model
                    # 注意：API密钥不保存在这里，由proxy_gemini_config.json管理
                }
            
            # 保存温度等通用配置
            if hasattr(self, 'temperature_spin'):
                config['temperature'] = self.temperature_spin.value()
            
            # 保存批量处理配置
            if hasattr(self, 'batch_size_spin'):
                config['batch_size'] = self.batch_size_spin.value()
            if hasattr(self, 'request_interval_spin'):
                config['request_interval'] = self.request_interval_spin.value()
            if hasattr(self, 'max_retries_spin'):
                config['max_retries'] = self.max_retries_spin.value()
            if hasattr(self, 'error_handling_combo'):
                config['error_handling'] = self.error_handling_combo.currentData()
            
            config['last_saved'] = datetime.now().isoformat()
            
            # 保存到文件
            with open("video_api_config.json", 'w', encoding='utf-8') as f:
                json.dump(config, f, ensure_ascii=False, indent=2)
            
            logging.info(f"✅ API配置已保存 (类型: {config.get('api_type', 'unknown')})")
            
        except Exception as e:
            logging.error(f"❌ 保存API配置失败: {e}", exc_info=True)

if __name__ == "__main__":
    # 测试代码
    from PyQt6.QtWidgets import QApplication
    import sys
    
    logging.basicConfig(level=logging.INFO)
    
    app = QApplication(sys.argv)
    dialog = VideoProcessDialog()
    dialog.show()
    sys.exit(app.exec())

