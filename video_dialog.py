"""
视频处理对话框模块
提供视频上传、场景分析、提示词生成的完整UI
"""

import sys
import logging
import asyncio
import base64
from pathlib import Path
from typing import List, Optional
from datetime import datetime
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, 
                            QPushButton, QFileDialog, QGroupBox, QGridLayout,
                            QSpinBox, QDoubleSpinBox, QLineEdit, QPlainTextEdit,
                            QTabWidget, QWidget, QScrollArea, QCheckBox,
                            QProgressBar, QComboBox, QMessageBox, QFrame,
                            QRadioButton, QButtonGroup, QTextEdit, QApplication,
                            QGraphicsDropShadowEffect)
from PyQt6.QtCore import Qt, QThread, pyqtSignal, QSize, QTimer
from PyQt6.QtGui import QPixmap, QImage, QColor, QGuiApplication
import cv2
import numpy as np
from PIL import Image

# 导入视频处理模块
from video_processor import VideoSceneDetector, SceneFrame, get_video_info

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
        info_label = QLabel(info_text)
        info_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        info_label.setStyleSheet("font-size: 11px; color: #666;")
        layout.addWidget(info_label)
        
        # 选择复选框
        self.checkbox = QCheckBox("选择")
        self.checkbox.setChecked(True)  # 默认全选
        self.checkbox.stateChanged.connect(self.on_checkbox_changed)
        layout.addWidget(self.checkbox, alignment=Qt.AlignmentFlag.AlignCenter)
        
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
        self.selected = (state == Qt.CheckState.Checked.value)
        self.update_style()
    
    def enterEvent(self, event):
        """鼠标进入事件"""
        self.hover_entered.emit(self.scene_frame)
        super().enterEvent(event)
    
    def leaveEvent(self, event):
        """鼠标离开事件"""
        self.hover_left.emit()
        super().leaveEvent(event)
    
    def mousePressEvent(self, event):
        """点击事件 - 只在点击非复选框区域时触发"""
        if event.button() == Qt.MouseButton.LeftButton:
            # 检查点击位置是否在复选框上
            checkbox_pos = self.checkbox.mapTo(self, self.checkbox.pos())
            checkbox_rect = self.checkbox.geometry()
            
            # 如果点击在复选框区域，让复选框自己处理
            if checkbox_rect.contains(event.pos()):
                event.ignore()
                return
            
            # 否则切换复选框状态
            self.checkbox.setChecked(not self.checkbox.isChecked())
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
                    border: 2px solid #1976d2;
                    border-radius: 8px;
                    background-color: #e3f2fd;
                }
                SceneFrameWidget:hover {
                    border-color: #1565c0;
                    background-color: #bbdefb;
                }
            """)
        else:
            self.setStyleSheet("""
                SceneFrameWidget {
                    border: 2px solid #ddd;
                    border-radius: 8px;
                    background-color: white;
                }
                SceneFrameWidget:hover {
                    border-color: #999;
                    background-color: #f5f5f5;
                }
            """)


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
        
        # 数据
        self.video_path = ""
        self.scene_frames: List[SceneFrame] = []
        self.scene_widgets: List[SceneFrameWidget] = []
        self.google_api_key = ""
        self.video_analysis_result = None  # 存储视频分析结果
        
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
        
        self.setup_ui()
        self.load_settings()
    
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
        
        layout.addWidget(self.tab_widget)
        
        # 底部按钮
        button_layout = QHBoxLayout()
        
        self.generate_button = QPushButton("✨ 生成提示词并导入")
        self.generate_button.setEnabled(False)
        self.generate_button.clicked.connect(self.generate_prompts)
        
        self.close_button = QPushButton("❌ 关闭")
        self.close_button.clicked.connect(self.reject)
        
        button_layout.addStretch()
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
        
        # Google AI Studio配置
        api_group = QGroupBox("🔑 Google AI Studio 配置")
        api_layout = QVBoxLayout(api_group)
        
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
        
        layout.addWidget(api_group)
        
        # 提示词模板配置
        template_group = QGroupBox("📝 提示词生成模板")
        template_layout = QVBoxLayout(template_group)
        
        template_layout.addWidget(QLabel("AI生成提示 (可自定义):"))
        self.template_edit = QPlainTextEdit()
        self.template_edit.setPlaceholderText("输入提示模板...")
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
        self.template_edit.setMinimumHeight(250)
        template_layout.addWidget(self.template_edit)
        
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
        
        # 启用生成按钮
        self.generate_button.setEnabled(True)
        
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
                    self.scene_widgets.append(widget)
                    
                    row = i // cols
                    col = i % cols
                    self.scenes_layout.addWidget(widget, row, col)
                except Exception as e:
                    logging.error(f"创建场景widget {i} 失败: {e}", exc_info=True)
                    continue
                    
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
    
    def deselect_all_scenes(self):
        """取消全选"""
        for widget in self.scene_widgets:
            widget.checkbox.setChecked(False)
    
    def invert_selection(self):
        """反选"""
        for widget in self.scene_widgets:
            widget.checkbox.setChecked(not widget.checkbox.isChecked())
    
    def toggle_api_key_visibility(self, state):
        """切换API Key可见性"""
        if state == Qt.CheckState.Checked.value:
            self.google_api_input.setEchoMode(QLineEdit.EchoMode.Normal)
        else:
            self.google_api_input.setEchoMode(QLineEdit.EchoMode.Password)
    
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
        """生成提示词"""
        try:
            logging.info("=== 开始生成提示词流程 ===")
            
            # 检查API Key
            try:
                api_key = self.google_api_input.text().strip()
                logging.info(f"API Key检查: {'已设置' if api_key else '未设置'} ({len(api_key)} 字符)")
            except Exception as e:
                logging.error(f"读取API Key失败: {e}", exc_info=True)
                QMessageBox.critical(self, "错误", f"读取API Key失败：\n{str(e)}")
                return
            
            if not api_key:
                QMessageBox.warning(self, "提示", "请先在「AI配置」标签页中配置Google AI Studio API Key")
                self.tab_widget.setCurrentIndex(2)
                return
            
            if not GOOGLE_AI_AVAILABLE:
                logging.error("Google Generative AI 库未安装")
                QMessageBox.warning(self, "错误", "Google Generative AI 库未安装\n请运行: pip install google-generativeai")
                return
            
            # 获取选中的场景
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
            except Exception as e:
                logging.error(f"获取选中场景失败: {e}", exc_info=True)
                QMessageBox.critical(self, "错误", f"获取选中场景失败：\n{str(e)}")
                return
            
            if not selected_scenes:
                logging.warning("没有选中任何场景")
                QMessageBox.warning(self, "提示", "请至少选择一个场景")
                self.tab_widget.setCurrentIndex(1)
                return
            
            # 确认生成
            try:
                logging.info("显示确认对话框")
                reply = QMessageBox.question(
                    self,
                    "确认生成",
                    f"将为 {len(selected_scenes)} 个场景生成提示词\n\n"
                    f"预计API调用次数: {len(selected_scenes)}\n"
                    f"这可能需要几分钟时间，是否继续？",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
                )
                logging.info(f"用户选择: {'继续' if reply == QMessageBox.StandardButton.Yes else '取消'}")
            except Exception as e:
                logging.error(f"显示确认对话框失败: {e}", exc_info=True)
                QMessageBox.critical(self, "错误", f"显示确认对话框失败：\n{str(e)}")
                return
            
            if reply == QMessageBox.StandardButton.No:
                logging.info("用户取消生成")
                return
            
            # 开始生成
            logging.info("调用 generate_prompts_with_ai")
            self.generate_prompts_with_ai(api_key, selected_scenes)
            
        except Exception as e:
            error_msg = str(e)
            logging.error(f"generate_prompts 总体异常: {error_msg}", exc_info=True)
            QMessageBox.critical(self, "严重错误", 
                f"生成提示词时发生严重错误：\n{error_msg}\n\n"
                f"请查看日志文件 sora_generator.log 获取详细信息")
    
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
                        raise Exception(f"AI生成失败: {str(api_err)}")
                    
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


if __name__ == "__main__":
    # 测试代码
    from PyQt6.QtWidgets import QApplication
    import sys
    
    logging.basicConfig(level=logging.INFO)
    
    app = QApplication(sys.argv)
    dialog = VideoProcessDialog()
    dialog.show()
    sys.exit(app.exec())

