import sys
import json
import logging
import aiohttp
import asyncio
import re
import pandas as pd
import os
import time
import base64
import shutil
import ssl
from pathlib import Path
from datetime import datetime
import concurrent.futures
from functools import partial
from PyQt6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, 
                            QHBoxLayout, QLabel, QLineEdit, QSpinBox, QPushButton,
                            QFileDialog, QListWidget, QTableWidget, QTableWidgetItem, 
                            QHeaderView, QDialog, QTextEdit, QComboBox, QCheckBox, QListWidgetItem,
                            QTreeWidget, QTreeWidgetItem, QMenu, QInputDialog, QMessageBox,
                            QSplitter, QPlainTextEdit, QGroupBox, QGridLayout, QScrollArea,
                            QFrame, QProgressBar, QTabWidget, QAbstractItemView, QStyledItemDelegate, QStyle)
from PyQt6.QtCore import Qt, pyqtSignal, QObject, QTimer, QSize
from PyQt6.QtGui import QPixmap, QImage, QFont, QPalette, QColor, QIcon, QTextOption

# 导入视频处理模块
try:
    from video_dialog import VideoProcessDialog
    VIDEO_PROCESSOR_AVAILABLE = True
except ImportError:
    VIDEO_PROCESSOR_AVAILABLE = False
    logging.warning("视频处理模块未正确安装，视频处理功能将不可用")

# 导入缩略图组件
try:
    from thumbnail_widgets import ThumbnailLabel, ThumbnailWidget, load_thumbnail_from_cv2
    THUMBNAIL_WIDGETS_AVAILABLE = True
except ImportError:
    logging.warning("缩略图组件模块未找到，原始图片显示功能受限")
    THUMBNAIL_WIDGETS_AVAILABLE = False

# 导入参考图管理对话框
try:
    from reference_dialog import ReferenceImagesDialog
    REFERENCE_DIALOG_AVAILABLE = True
except ImportError:
    logging.warning("参考图管理对话框未找到，参考图功能受限")
    REFERENCE_DIALOG_AVAILABLE = False

# 导入图片画廊对话框
try:
    from image_gallery_dialog import ImageGalleryDialog
    IMAGE_GALLERY_AVAILABLE = True
except ImportError:
    logging.warning("图片画廊对话框未找到，画廊功能受限")
    IMAGE_GALLERY_AVAILABLE = False

# 导入多账号池管理
try:
    from account_pool import get_account_pool
    ACCOUNT_POOL_AVAILABLE = True
except ImportError:
    logging.warning("多账号池管理模块未找到，多账号功能受限")
    ACCOUNT_POOL_AVAILABLE = False
    GALLERY_DIALOG_AVAILABLE = False

# 导入角色库管理
try:
    from character_manager_dialog import CharacterManagerDialog
    from character_library import get_character_library
    CHARACTER_LIBRARY_AVAILABLE = True
except ImportError:
    logging.warning("角色库管理模块未找到，角色库功能受限")
    CHARACTER_LIBRARY_AVAILABLE = False

# 导入智能匹配模块
try:
    from character_matcher import SmartMatcher
    from match_result_dialog import MatchResultDialog
    from batch_match_dialog import BatchMatchDialog
    SMART_MATCHER_AVAILABLE = True
except ImportError:
    logging.warning("智能匹配模块未找到，自动匹配功能受限")
    SMART_MATCHER_AVAILABLE = False

# 导入声音播放模块
try:
    import winsound  # Windows系统声音
except ImportError:
    winsound = None

try:
    import subprocess  # 跨平台声音播放
except ImportError:
    subprocess = None

def get_app_path():
    """获取应用程序路径，支持打包后的exe"""
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).parent
    else:
        return Path(__file__).parent

APP_PATH = get_app_path()
IMAGES_PATH = APP_PATH / 'images'

# API平台配置（生成图片数量限制和计费信息）
API_CONFIGS = {
    "云雾": {
        "max_images": 2,  # 实测只返回2张
        "billing": "按张计费（推测）",
        "notes": "通过云雾AI中转，实际返回2张图片"
    },
    "apicore": {
        "max_images": 2,  # 需要测试确认
        "billing": "待确认",
        "notes": "需要实际测试确认返回数量"
    },
    "API易": {
        "max_images": 1,  # DALL-E 3只支持1张
        "billing": "按张计费 ($0.04-0.08/张)",
        "notes": "使用DALL-E 3模型，只支持单张生成"
    },
    "官方DALL-E 2": {
        "max_images": 4,  # 调整为1-4张（实用范围）
        "billing": "按张计费 ($0.02/张)",
        "notes": "OpenAI官方API，支持批量生成"
    },
    "默认": {
        "max_images": 2,  # 保守设置
        "billing": "未知",
        "notes": "未知平台，使用默认设置"
    }
}

def setup_ssl_context():
    """设置SSL上下文，解决证书验证问题"""
    try:
        # 创建SSL上下文
        ssl_context = ssl.create_default_context()
        
        # 针对macOS系统的特殊处理
        if sys.platform == "darwin":  # macOS
            try:
                # 尝试加载系统证书
                import certifi
                ssl_context.load_verify_locations(certifi.where())
                logging.info("已加载macOS系统证书")
            except ImportError:
                logging.info("certifi库未安装，跳过证书加载")
        
        # 为了兼容性，禁用主机名检查和证书验证
        ssl_context.check_hostname = False
        ssl_context.verify_mode = ssl.CERT_NONE
        
        logging.info("SSL上下文已配置 (跳过证书验证)")
        return ssl_context
        
    except Exception as e:
        logging.warning(f"SSL配置失败，将完全禁用SSL验证: {e}")
        return False

def ensure_images_directory():
    """确保images目录存在"""
    if not IMAGES_PATH.exists():
        IMAGES_PATH.mkdir(parents=True, exist_ok=True)
        logging.info(f"创建图片目录: {IMAGES_PATH}")

def create_category_directory(category_name):
    """创建分类目录"""
    ensure_images_directory()
    category_path = IMAGES_PATH / category_name
    if not category_path.exists():
        category_path.mkdir(parents=True, exist_ok=True)
        logging.info(f"创建分类目录: {category_path}")
    return category_path

def rename_category_directory(old_name, new_name):
    """重命名分类目录"""
    ensure_images_directory()
    old_path = IMAGES_PATH / old_name
    new_path = IMAGES_PATH / new_name
    
    if old_path.exists() and not new_path.exists():
        old_path.rename(new_path)
        logging.info(f"重命名分类目录: {old_path} -> {new_path}")
    elif not old_path.exists():
        # 如果旧目录不存在，创建新目录
        create_category_directory(new_name)

def delete_category_directory(category_name):
    """删除分类目录及其所有内容"""
    ensure_images_directory()
    category_path = IMAGES_PATH / category_name
    if category_path.exists():
        shutil.rmtree(category_path)
        logging.info(f"删除分类目录: {category_path}")

def copy_image_to_category(source_path, category_name, image_name):
    """复制图片到分类目录"""
    category_path = create_category_directory(category_name)
    
    # 获取文件扩展名
    source_ext = Path(source_path).suffix
    if not source_ext:
        source_ext = '.png'  # 默认扩展名
    
    # 构建目标文件路径
    target_filename = f"{image_name}{source_ext}"
    target_path = category_path / target_filename
    
    # 复制文件
    shutil.copy2(source_path, target_path)
    logging.info(f"复制图片: {source_path} -> {target_path}")
    
    # 返回相对路径
    return f"images/{category_name}/{target_filename}"

def image_to_base64(image_path):
    """将图片文件转换为base64编码"""
    try:
        with open(image_path, 'rb') as image_file:
            encoded = base64.b64encode(image_file.read()).decode('utf-8')
            # 根据文件扩展名确定MIME类型
            ext = Path(image_path).suffix.lower()
            if ext in ['.jpg', '.jpeg']:
                mime_type = 'image/jpeg'
            elif ext == '.png':
                mime_type = 'image/png'
            elif ext == '.gif':
                mime_type = 'image/gif'
            elif ext == '.webp':
                mime_type = 'image/webp'
            else:
                mime_type = 'image/png'  # 默认
            
            return f"data:{mime_type};base64,{encoded}"
    except Exception as e:
        logging.error(f"转换图片为base64失败: {e}")
        return None

# 配置日志 - 使用更可靠的配置方式
# 清除所有现有的handlers，避免重复配置
for handler in logging.root.handlers[:]:
    logging.root.removeHandler(handler)

# 创建文件处理器
log_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'sora_generator.log')
file_handler = logging.FileHandler(log_file, encoding='utf-8', mode='a')
file_handler.setLevel(logging.INFO)

# 创建控制台处理器（用于调试）
console_handler = logging.StreamHandler(sys.stdout)
console_handler.setLevel(logging.INFO)

# 设置格式
formatter = logging.Formatter('%(asctime)s - %(levelname)s - %(message)s')
file_handler.setFormatter(formatter)
console_handler.setFormatter(formatter)

# 配置根日志记录器
logging.root.setLevel(logging.INFO)
logging.root.addHandler(file_handler)
logging.root.addHandler(console_handler)

# 测试日志记录
logging.info("=" * 80)
logging.info(f"🚀 程序启动 - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
logging.info(f"📁 工作目录: {os.getcwd()}")
logging.info(f"📝 日志文件: {log_file}")
logging.info("=" * 80)

class WorkerSignals(QObject):
    finished = pyqtSignal(str, str, str)  # 提示词, 图片URL, 编号
    error = pyqtSignal(str, str)     # 提示词, 错误信息
    progress = pyqtSignal(str, str)  # 提示词, 状态信息
    download_complete = pyqtSignal(str, str)  # 提示词, 文件名

class AsyncWorker:
    """异步Worker类，使用协程替代线程"""
    def __init__(self, prompt, api_key, image_data=None, api_platform="云雾", retry_count=3, number=None, signals=None, num_images=4):
        self.prompt = prompt
        self.api_key = api_key
        self.image_data = image_data or []  # 现在包含{'name': '', 'url': '', 'path': ''} 的数据
        self.api_platform = api_platform
        self.retry_count = retry_count
        self.number = number
        self.signals = signals  # 从外部传入信号对象
        self.num_images = num_images  # 生成图片数量（1-4张）
        
    async def run(self):
        logging.info(f"🚀 AsyncWorker.run() 开始执行")
        logging.info(f"  提示词: {self.prompt[:100]}...")
        logging.info(f"  API平台: {self.api_platform}")
        
        # ✅ 增强：显示参考图详情
        if self.image_data:
            logging.info(f"  📸 参考图数量: {len(self.image_data)}")
            for idx, img in enumerate(self.image_data):
                img_name = img.get('name', '未命名')
                img_path = img.get('path', img.get('url', ''))
                if img_path:
                    # 只显示文件名，路径太长
                    display_path = os.path.basename(img_path) if img_path else '无路径'
                    logging.info(f"    [{idx+1}] {img_name} → {display_path}")
                else:
                    logging.info(f"    [{idx+1}] {img_name}")
        else:
            logging.info(f"  📸 无参考图")
        
        try:
            # 发送进度信号
            logging.info(f"  发送进度信号: 生成中...")
            try:
                self.signals.progress.emit(self.prompt, "生成中...")
                logging.info(f"  进度信号发送成功")
            except Exception as e:
                logging.error(f"  ❌ 进度信号发送失败: {e}", exc_info=True)
            
            # 验证API密钥
            logging.info(f"  验证API密钥...")
            if not self.api_key:
                logging.error(f"  ❌ API密钥为空")
                raise ValueError("API密钥不能为空")
            
            # 记录密钥格式信息（不显示完整密钥）
            key_prefix = self.api_key[:10] if len(self.api_key) > 10 else self.api_key[:3]
            key_length = len(self.api_key)
            logging.info(f"  API密钥格式: {key_prefix}... (长度: {key_length})")
            logging.info(f"  API密钥验证通过")
                
            # 构建API请求
            logging.info(f"  构建API请求...")
            if self.api_platform == "云雾":
                api_url = "https://yunwu.ai/v1/chat/completions"
            elif self.api_platform == "apicore":
                api_url = "https://api.apicore.ai/v1/chat/completions"
            else:  # API易
                api_url = "https://vip.apiyi.com/v1/chat/completions"
            
            logging.info(f"  API URL: {api_url}")
            
            headers = {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}"
            }
            logging.info(f"  请求头已设置 (API Key: {self.api_key[:20]}...)")
            
            # 构建消息内容
            logging.info(f"  构建消息内容...")
            content = [{"type": "text", "text": self.prompt}]
            logging.info(f"  基础文本内容已添加")
            
            # 记录图片路径信息用于日志
            image_path_info = []
            
            # 添加图片（支持URL和本地文件）
            for img_data in self.image_data:
                if 'path' in img_data and img_data['path']:
                    # 本地图片，转换为base64
                    local_path = APP_PATH / img_data['path']
                    if local_path.exists():
                        base64_url = image_to_base64(local_path)
                        if base64_url:
                            content.append({
                                "type": "image_url",
                                "image_url": {"url": base64_url}
                            })
                            # 记录路径信息用于日志
                            image_path_info.append(f"本地图片: {img_data['name']} -> {img_data['path']}")
                            logging.info(f"添加本地图片: {img_data['name']} -> {img_data['path']}")
                        else:
                            logging.warning(f"本地图片转换base64失败: {img_data['path']}")
                    else:
                        logging.warning(f"本地图片文件不存在: {img_data['path']}")
                elif 'url' in img_data and img_data['url']:
                    # 网络图片，使用URL
                    content.append({
                        "type": "image_url",
                        "image_url": {"url": img_data['url']}
                    })
                    # 记录URL信息用于日志
                    image_path_info.append(f"网络图片: {img_data['name']} -> {img_data['url']}")
                    logging.info(f"添加网络图片: {img_data['name']} -> {img_data['url']}")
            
            # 获取生成图片数量配置并根据API平台限制调整
            num_images = getattr(self, 'num_images', 4)
            
            # 根据API平台获取最大支持数量
            platform_config = API_CONFIGS.get(self.api_platform, API_CONFIGS["默认"])
            max_for_platform = platform_config["max_images"]
            
            # 如果请求数量超过平台限制，自动调整
            if num_images > max_for_platform:
                logging.warning(f"  ⚠️ 请求数量({num_images})超过平台限制({max_for_platform})，自动调整为{max_for_platform}张")
                num_images = max_for_platform
            
            logging.info(f"  🌐 API平台: {self.api_platform}")
            logging.info(f"  📊 平台最大支持: {max_for_platform}张/次")
            logging.info(f"  💵 计费方式: {platform_config['billing']}")
            logging.info(f"  📝 说明: {platform_config['notes']}")
            logging.info(f"  📸 本次请求: {num_images}张")
            
            payload = {
                "model": "sora_image",
                "n": num_images,  # 生成图片数量（根据平台限制调整）
                "messages": [
                    {
                        "role": "system",
                        "content": "You are a helpful assistant."
                    },
                    {
                        "role": "user",
                        "content": content
                    }
                ]
            }
            
            logging.info(f"  请求生成图片数量: {num_images} 张")
            
            # 记录请求信息
            logging.info("发送API请求:")
            logging.info(f"URL: {api_url}")
            
            # 创建用于日志记录的payload副本，替换BASE64图片数据为路径信息
            log_payload = payload.copy()
            if 'messages' in log_payload:
                log_messages = []
                for msg in log_payload['messages']:
                    log_msg = msg.copy()
                    if 'content' in msg and isinstance(msg['content'], list):
                        log_content = []
                        image_index = 0  # 图片索引计数器
                        for item in msg['content']:
                            if item.get('type') == 'image_url' and 'image_url' in item:
                                # 替换BASE64数据为实际路径信息
                                if image_index < len(image_path_info):
                                    path_info = image_path_info[image_index]
                                    log_item = {
                                        "type": "image_url",
                                        "image_url": {"url": f"[{path_info}]"}
                                    }
                                else:
                                    log_item = {
                                        "type": "image_url",
                                        "image_url": {"url": "[图片路径信息缺失]"}
                                    }
                                log_content.append(log_item)
                                image_index += 1
                            else:
                                log_content.append(item)
                        log_msg['content'] = log_content
                    log_messages.append(log_msg)
                log_payload['messages'] = log_messages
            
            logging.info(f"请求参数: {json.dumps(log_payload, ensure_ascii=False, indent=2)}")
            
            # 发送异步请求(带重试机制)
            logging.info(f"  准备发送API请求 (重试次数: {self.retry_count})...")
            retry_times = 0
            while retry_times <= self.retry_count:
                logging.info(f"  >>> 第 {retry_times + 1} 次尝试...")
                try:
                    # 添加随机延迟，避免同时发送大量请求
                    import random
                    delay = random.uniform(0.1, 0.5)
                    logging.info(f"  随机延迟 {delay:.2f} 秒...")
                    await asyncio.sleep(delay)
                    logging.info(f"  延迟结束，准备创建HTTP会话...")
                    
                    # 使用aiohttp发送异步请求
                    timeout = aiohttp.ClientTimeout(total=600)
                    logging.info(f"  超时设置: 600秒")
                    
                    # 使用统一的SSL配置
                    logging.info(f"  配置SSL上下文...")
                    ssl_context = setup_ssl_context()
                    logging.info(f"  创建TCP连接器...")
                    connector = aiohttp.TCPConnector(ssl=ssl_context)
                    logging.info(f"  连接器创建成功")
                    
                    logging.info(f"  创建aiohttp ClientSession...")
                    async with aiohttp.ClientSession(timeout=timeout, connector=connector) as session:
                        logging.info(f"  ClientSession创建成功")
                        logging.info(f"  发送POST请求到: {api_url}")
                        async with session.post(
                            api_url, 
                            headers=headers, 
                            json=payload
                        ) as response:
                            logging.info(f"  POST请求已发送，等待响应...")
                            # 记录响应信息
                            logging.info(f"API响应状态码: {response.status}")
                            response_text = await response.text()
                            logging.info(f"API响应内容: {response_text}")
                            
                            response.raise_for_status()
                            data = await response.json()
                            
                            # 提取所有生成的图片URL
                            image_urls = []
                            
                            # 检查是否有多个choices（有些API在choices中返回多张图片）
                            choices = data.get("choices", [])
                            logging.info(f"  API返回了 {len(choices)} 个choices")
                            
                            for idx, choice in enumerate(choices):
                                content = choice.get("message", {}).get("content", "")
                                logging.info(f"  处理第 {idx+1} 个choice，content长度: {len(content)}")
                                
                                # 尝试多种格式的图片URL（适配云雾API升级后的新格式）
                                # 使用findall提取所有匹配的URL（支持一个content中有多张图片）
                                urls_in_content = re.findall(r'(?:\[点击下载\]|!\[图片\]|\[image\])\((.*?)\)', content)
                                
                                if urls_in_content:
                                    logging.info(f"  在choice {idx+1} 中找到 {len(urls_in_content)} 个图片URL")
                                    image_urls.extend(urls_in_content)
                                    for url in urls_in_content:
                                        logging.info(f"    图片URL: {url}")
                            
                            if image_urls:
                                logging.info(f"✅ 成功提取 {len(image_urls)} 张图片URL")
                                # 将多个URL用分隔符连接（后续需要分割处理）
                                urls_string = "|||".join(image_urls)  # 使用特殊分隔符
                                self.signals.finished.emit(self.prompt, urls_string, self.number or "")
                                return
                            else:
                                error_msg = "响应中没有找到图片URL"
                                logging.error(error_msg)
                                logging.error(f"完整响应数据: {json.dumps(data, ensure_ascii=False, indent=2)[:500]}...")
                                raise ValueError(error_msg)
                        
                except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as e:
                    retry_times += 1
                    if retry_times <= self.retry_count:
                        logging.warning(f"请求失败,正在进行第{retry_times}次重试: {str(e)}")
                        self.signals.progress.emit(self.prompt, f"重试中 ({retry_times}/{self.retry_count})...")
                        await asyncio.sleep(1)  # 异步延迟
                        continue
                    else:
                        error_msg = f"请求失败(已重试{self.retry_count}次): {str(e)}"
                        logging.error(error_msg)
                        self.signals.error.emit(self.prompt, error_msg)
                        return
                        
        except Exception as e:
            error_msg = f"发生错误: {str(e)}"
            logging.error(error_msg)
            self.signals.error.emit(self.prompt, error_msg)

class KeyEditDialog(QDialog):
    """密钥编辑对话框"""
    
    def __init__(self, parent=None, key_data=None):
        super().__init__(parent)
        self.setWindowTitle("🔑 密钥编辑" if key_data else "🔑 新建密钥")
        self.resize(400, 300)
        self.setModal(True)
        
        self.key_data = key_data.copy() if key_data else None
        self.setup_ui()
        
        if self.key_data:
            self.load_key_data()
    
    def setup_ui(self):
        """设置UI界面"""
        layout = QVBoxLayout(self)
        layout.setSpacing(20)
        layout.setContentsMargins(20, 20, 20, 20)
        
        # 密钥名称
        name_layout = QHBoxLayout()
        name_layout.addWidget(QLabel("密钥名称:"))
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("请输入容易识别的名称，如：我的云雾密钥")
        name_layout.addWidget(self.name_input)
        layout.addLayout(name_layout)
        
        # API平台
        platform_layout = QHBoxLayout()
        platform_layout.addWidget(QLabel("API平台:"))
        self.platform_combo = QComboBox()
        self.platform_combo.addItems(["云雾", "API易", "apicore"])
        platform_layout.addWidget(self.platform_combo)
        layout.addLayout(platform_layout)
        
        # API密钥
        key_layout = QVBoxLayout()
        key_layout.addWidget(QLabel("API密钥:"))
        self.key_input = QLineEdit()
        self.key_input.setPlaceholderText("请输入完整的API密钥...")
        key_layout.addWidget(self.key_input)
        
        # 显示/隐藏密钥按钮
        key_toggle_layout = QHBoxLayout()
        key_toggle_layout.addStretch()
        self.show_key_checkbox = QCheckBox("显示密钥")
        self.show_key_checkbox.toggled.connect(self.toggle_key_visibility)
        key_toggle_layout.addWidget(self.show_key_checkbox)
        key_layout.addLayout(key_toggle_layout)
        
        layout.addLayout(key_layout)
        
        # 提示信息
        tips_label = QLabel("""
<b>提示:</b><br>
• 密钥名称用于在基础配置中快速识别和选择<br>
• 请确保API密钥的有效性和平台匹配<br>
• 密钥信息会加密保存在本地配置文件中
        """)
        tips_label.setWordWrap(True)
        tips_label.setStyleSheet("color: #666; background-color: #f8f9fa; padding: 10px; border-radius: 6px; font-size: 12px;")
        layout.addWidget(tips_label)
        
        layout.addStretch()
        
        # 底部按钮
        button_layout = QHBoxLayout()
        
        self.save_button = QPushButton("✅ 保存")
        self.cancel_button = QPushButton("❌ 取消")
        
        self.save_button.clicked.connect(self.save_key)
        self.cancel_button.clicked.connect(self.reject)
        
        button_layout.addStretch()
        button_layout.addWidget(self.save_button)
        button_layout.addWidget(self.cancel_button)
        
        layout.addLayout(button_layout)
        
        # 设置默认按钮
        self.save_button.setDefault(True)
        
        # 默认隐藏密钥
        self.key_input.setEchoMode(QLineEdit.EchoMode.Password)
    
    def toggle_key_visibility(self, checked):
        """切换密钥显示/隐藏"""
        if checked:
            self.key_input.setEchoMode(QLineEdit.EchoMode.Normal)
        else:
            self.key_input.setEchoMode(QLineEdit.EchoMode.Password)
    
    def load_key_data(self):
        """加载已有密钥数据"""
        self.name_input.setText(self.key_data['name'])
        self.platform_combo.setCurrentText(self.key_data['platform'])
        self.key_input.setText(self.key_data['api_key'])
    
    def save_key(self):
        """保存密钥"""
        # 验证输入
        name = self.name_input.text().strip()
        platform = self.platform_combo.currentText()
        api_key = self.key_input.text().strip()
        
        if not name:
            QMessageBox.warning(self, "提示", "请输入密钥名称")
            self.name_input.setFocus()
            return
        
        if not api_key:
            QMessageBox.warning(self, "提示", "请输入API密钥")
            self.key_input.setFocus()
            return
        
        # 检查名称是否重复（编辑时排除自己）
        parent_dialog = self.parent()
        if hasattr(parent_dialog, 'key_library'):
            existing_names = set(parent_dialog.key_library.keys())
            if self.key_data:  # 编辑模式，排除自己的原名称
                existing_names.discard(self.key_data['name'])
            
            if name in existing_names:
                QMessageBox.warning(self, "提示", f"密钥名称 '{name}' 已存在，请使用其他名称")
                self.name_input.setFocus()
                return
        
        # 构建密钥数据
        current_time = time.strftime('%Y-%m-%d %H:%M:%S')
        self.result_key_data = {
            'name': name,
            'api_key': api_key,
            'platform': platform,
            'created_time': self.key_data.get('created_time', current_time) if self.key_data else current_time,
            'last_used': self.key_data.get('last_used', '从未使用') if self.key_data else '从未使用'
        }
        
        self.accept()
    
    def get_key_data(self):
        """获取密钥数据"""
        return getattr(self, 'result_key_data', {})

class SettingsDialog(QDialog):
    """统一设置管理对话框"""
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("⚙️ 设置管理中心")
        self.resize(1100, 750)
        self.setMinimumSize(900, 650)
        
        # 从父窗口获取数据
        if parent:
            self.api_key = parent.api_key
            self.api_platform = parent.api_platform
            self.thread_count = parent.thread_count
            self.retry_count = parent.retry_count
            self.save_path = parent.save_path
            self.image_ratio = parent.image_ratio
            self.num_images = getattr(parent, 'num_images', 2)  # 默认生成2张
            self.style_library = parent.style_library.copy()
            self.category_links = parent.category_links.copy()
            self.current_style = parent.current_style
            self.custom_style_content = parent.custom_style_content
            self.key_library = parent.key_library.copy()
            self.current_key_name = parent.current_key_name
        else:
            self.api_key = ""
            self.api_platform = "云雾"
            self.thread_count = 5
            self.retry_count = 3
            self.save_path = ""
            self.image_ratio = "3:2"
            self.num_images = 2  # 默认生成2张
            self.style_library = {}
            self.category_links = {}
            self.current_style = ""
            self.custom_style_content = ""
            self.key_library = {}
            self.current_key_name = ""
        
        self.setup_ui()
        self.load_settings()
        
    def setup_ui(self):
        """设置UI界面"""
        layout = QVBoxLayout(self)
        
        # 创建标签页
        self.tab_widget = QTabWidget()
        
        # 基础配置标签页
        self.create_config_tab()
        
        # 密钥库管理标签页（放在基础配置右边）
        self.create_key_tab()
        
        # 风格库管理标签页
        self.create_style_tab()
        
        # 参考图管理标签页
        self.create_image_tab()
        
        layout.addWidget(self.tab_widget)
        
        # 底部按钮
        button_layout = QHBoxLayout()
        
        self.ok_button = QPushButton("✅ 确定")
        self.ok_button.clicked.connect(self.accept_settings)
        
        self.cancel_button = QPushButton("❌ 取消")
        self.cancel_button.clicked.connect(self.reject)
        
        button_layout.addStretch()
        button_layout.addWidget(self.ok_button)
        button_layout.addWidget(self.cancel_button)
        
        layout.addLayout(button_layout)
        
        # 设置现代化样式
        self.setStyleSheet("""
            QTabWidget::pane {
                border: 1px solid #ddd;
                border-radius: 8px;
                background-color: white;
            }
            
            QTabWidget::tab-bar {
                alignment: left;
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
        """)
    
    def create_config_tab(self):
        """创建基础配置标签页"""
        config_widget = QWidget()
        layout = QVBoxLayout(config_widget)
        layout.setSpacing(20)
        layout.setContentsMargins(20, 20, 20, 20)
        
        # 密钥选择区域
        key_select_group = QGroupBox("🔑 密钥选择")
        key_select_layout = QGridLayout(key_select_group)
        
        key_select_layout.addWidget(QLabel("选择密钥:"), 0, 0)
        self.key_selector_combo = QComboBox()
        self.key_selector_combo.setMinimumWidth(300)
        self.key_selector_combo.addItem("请先在密钥库中添加密钥...")
        self.key_selector_combo.currentTextChanged.connect(self.on_key_selected)
        key_select_layout.addWidget(self.key_selector_combo, 0, 1)
        
        # 当前密钥信息显示
        key_select_layout.addWidget(QLabel("当前平台:"), 1, 0)
        self.current_platform_label = QLabel("--")
        self.current_platform_label.setStyleSheet("font-weight: bold; color: #1976d2;")
        key_select_layout.addWidget(self.current_platform_label, 1, 1)
        
        key_select_layout.addWidget(QLabel("最后使用:"), 2, 0)
        self.current_last_used_label = QLabel("--")
        self.current_last_used_label.setStyleSheet("color: #666;")
        key_select_layout.addWidget(self.current_last_used_label, 2, 1)
        
        # 提示信息
        tips_label = QLabel("💡 请在「密钥库」标签页中添加和管理您的API密钥")
        tips_label.setStyleSheet("color: #666; font-style: italic; margin-top: 10px;")
        key_select_layout.addWidget(tips_label, 3, 0, 1, 2)
        
        layout.addWidget(key_select_group)
        
        # 生成参数区域
        params_group = QGroupBox("⚡ 生成参数")
        params_layout = QGridLayout(params_group)
        
        params_layout.addWidget(QLabel("并发线程数:"), 0, 0)
        self.thread_spin = QSpinBox()
        self.thread_spin.setRange(1, 2000)
        self.thread_spin.setSuffix(" 个")
        params_layout.addWidget(self.thread_spin, 0, 1)
        
        params_layout.addWidget(QLabel("失败重试次数:"), 0, 2)
        self.retry_spin = QSpinBox()
        self.retry_spin.setRange(0, 5)
        self.retry_spin.setSuffix(" 次")
        params_layout.addWidget(self.retry_spin, 0, 3)
        
        params_layout.addWidget(QLabel("图片比例:"), 1, 0)
        self.ratio_combo = QComboBox()
        self.ratio_combo.addItems(["3:2", "2:3", "9:16"])
        params_layout.addWidget(self.ratio_combo, 1, 1)
        
        # 生成图片数量
        params_layout.addWidget(QLabel("生成数量:"), 1, 2)
        self.num_images_combo = QComboBox()
        self.num_images_combo.addItems(["1张", "2张", "3张", "4张"])
        self.num_images_combo.setToolTip("每次API请求生成的图片数量（1-4张）\n实际数量受API平台限制（云雾:2张, API易:1张）")
        params_layout.addWidget(self.num_images_combo, 1, 3)
        
        # 添加平台限制说明
        platform_limit_label = QLabel("💡 实际数量受API平台限制")
        platform_limit_label.setStyleSheet("color: #666; font-size: 11px; font-style: italic;")
        platform_limit_label.setWordWrap(True)
        params_layout.addWidget(platform_limit_label, 2, 0, 1, 4)
        
        layout.addWidget(params_group)
        
        # 保存路径区域
        path_group = QGroupBox("📁 保存设置")
        path_layout = QHBoxLayout(path_group)
        
        path_layout.addWidget(QLabel("保存路径:"))
        self.path_input = QLineEdit()
        self.path_input.setPlaceholderText("选择图片保存路径...")
        path_layout.addWidget(self.path_input)
        
        self.path_button = QPushButton("📁 浏览")
        self.path_button.clicked.connect(self.select_save_path)
        path_layout.addWidget(self.path_button)
        
        layout.addWidget(path_group)
        
        # 使用提示
        tips_group = QGroupBox("💡 使用提示")
        tips_layout = QVBoxLayout(tips_group)
        
        tips_text = QLabel("""
<b>API配置提示:</b><br>
• 请确保API密钥有效且有足够额度<br>
• 不同平台的API调用限制可能不同<br><br>

<b>性能优化建议:</b><br>
• 线程数建议根据API平台限制设置（通常1-50个）<br>
• 过多线程可能导致API限流<br>
• 重试次数建议设置2-3次
        """)
        tips_text.setWordWrap(True)
        tips_text.setStyleSheet("color: #666; background-color: #f8f9fa; padding: 15px; border-radius: 6px;")
        tips_layout.addWidget(tips_text)
        
        layout.addWidget(tips_group)
        layout.addStretch()
        
        self.tab_widget.addTab(config_widget, "⚙️ 基础配置")
    
    def create_style_tab(self):
        """创建风格库管理标签页"""
        style_widget = QWidget()
        layout = QVBoxLayout(style_widget)
        layout.setSpacing(16)
        layout.setContentsMargins(20, 20, 20, 20)
        
        # 顶部操作区域
        top_layout = QHBoxLayout()
        
        # 风格选择
        top_layout.addWidget(QLabel("当前风格:"))
        self.style_combo = QComboBox()
        self.style_combo.setMinimumWidth(200)
        self.style_combo.addItem("选择风格...")
        self.style_combo.currentTextChanged.connect(self.on_style_changed)
        top_layout.addWidget(self.style_combo)
        
        top_layout.addStretch()
        
        # 快速操作按钮
        self.new_style_button = QPushButton("➕ 新建")
        self.copy_style_button = QPushButton("📋 复制")
        self.delete_style_button = QPushButton("🗑️ 删除")
        
        self.new_style_button.clicked.connect(self.new_style)
        self.copy_style_button.clicked.connect(self.copy_style)
        self.delete_style_button.clicked.connect(self.delete_style)
        
        top_layout.addWidget(self.new_style_button)
        top_layout.addWidget(self.copy_style_button)
        top_layout.addWidget(self.delete_style_button)
        
        layout.addLayout(top_layout)
        
        # 主要内容区域
        main_splitter = QSplitter(Qt.Orientation.Horizontal)
        
        # 左侧：风格列表
        left_widget = QWidget()
        left_layout = QVBoxLayout(left_widget)
        
        left_layout.addWidget(QLabel("风格列表"))
        self.style_list = QListWidget()
        self.style_list.setMinimumWidth(220)
        self.style_list.currentItemChanged.connect(self.on_style_list_changed)
        left_layout.addWidget(self.style_list)
        
        # 导入导出按钮
        io_layout = QHBoxLayout()
        self.import_style_button = QPushButton("📁 导入")
        self.export_style_button = QPushButton("📤 导出")
        self.reset_style_button = QPushButton("🔄 重置")
        
        self.import_style_button.clicked.connect(self.import_styles)
        self.export_style_button.clicked.connect(self.export_styles)
        self.reset_style_button.clicked.connect(self.reset_default_styles)
        
        io_layout.addWidget(self.import_style_button)
        io_layout.addWidget(self.export_style_button)
        io_layout.addWidget(self.reset_style_button)
        left_layout.addLayout(io_layout)
        
        # 右侧：风格编辑
        right_widget = QWidget()
        right_layout = QVBoxLayout(right_widget)
        
        # 风格名称
        name_layout = QHBoxLayout()
        name_layout.addWidget(QLabel("风格名称:"))
        self.style_name_input = QLineEdit()
        self.style_name_input.setPlaceholderText("请输入风格名称...")
        name_layout.addWidget(self.style_name_input)
        right_layout.addLayout(name_layout)
        
        # 风格内容
        right_layout.addWidget(QLabel("风格内容:"))
        self.style_content_edit = QPlainTextEdit()
        self.style_content_edit.setPlaceholderText("请输入风格描述内容...\n\n例如：\n极致的超写实主义照片风格，画面呈现出顶级数码单反相机的拍摄效果...")
        right_layout.addWidget(self.style_content_edit)
        
        # 字符计数和保存按钮
        bottom_layout = QHBoxLayout()
        self.style_char_count = QLabel("字符数: 0")
        self.style_char_count.setStyleSheet("color: #666;")
        bottom_layout.addWidget(self.style_char_count)
        
        bottom_layout.addStretch()
        
        self.save_style_button = QPushButton("💾 保存风格")
        self.save_style_button.clicked.connect(self.save_current_style)
        bottom_layout.addWidget(self.save_style_button)
        
        right_layout.addLayout(bottom_layout)
        
        # 添加到分割器
        main_splitter.addWidget(left_widget)
        main_splitter.addWidget(right_widget)
        main_splitter.setSizes([250, 550])
        
        layout.addWidget(main_splitter)
        
        # 绑定文本变化事件
        self.style_name_input.textChanged.connect(self.update_style_char_count)
        self.style_content_edit.textChanged.connect(self.update_style_char_count)
        self.style_content_edit.textChanged.connect(self.on_style_content_changed)
        
        self.current_style_name = ""
        self.tab_widget.addTab(style_widget, "🎨 风格库")
    
    def create_image_tab(self):
        """创建参考图管理标签页"""
        image_widget = QWidget()
        layout = QVBoxLayout(image_widget)
        layout.setSpacing(16)
        layout.setContentsMargins(20, 20, 20, 20)
        
        # 顶部操作区域
        top_layout = QHBoxLayout()
        
        top_layout.addWidget(QLabel("分类管理:"))
        
        self.new_category_button = QPushButton("➕ 新建分类")
        self.rename_category_button = QPushButton("📝 重命名")
        self.delete_category_button = QPushButton("🗑️ 删除分类")
        
        self.new_category_button.clicked.connect(self.new_category)
        self.rename_category_button.clicked.connect(self.rename_category)
        self.delete_category_button.clicked.connect(self.delete_category)
        
        top_layout.addWidget(self.new_category_button)
        top_layout.addWidget(self.rename_category_button)
        top_layout.addWidget(self.delete_category_button)
        top_layout.addStretch()
        
        layout.addLayout(top_layout)
        
        # 主要内容区域
        main_splitter = QSplitter(Qt.Orientation.Horizontal)
        
        # 左侧：分类列表
        left_widget = QWidget()
        left_layout = QVBoxLayout(left_widget)
        
        left_layout.addWidget(QLabel("图片分类"))
        self.category_list = QListWidget()
        self.category_list.setMinimumWidth(200)
        self.category_list.currentItemChanged.connect(self.on_category_changed)
        left_layout.addWidget(self.category_list)
        
        # 右侧：图片管理
        right_widget = QWidget()
        right_layout = QVBoxLayout(right_widget)
        
        # 图片操作按钮
        image_buttons_layout = QHBoxLayout()
        image_buttons_layout.addWidget(QLabel("图片管理:"))
        
        self.add_image_button = QPushButton("➕ 添加图片")
        self.delete_image_button = QPushButton("🗑️ 删除选中")
        
        self.add_image_button.clicked.connect(self.add_image)
        self.delete_image_button.clicked.connect(self.delete_image)
        
        image_buttons_layout.addWidget(self.add_image_button)
        image_buttons_layout.addWidget(self.delete_image_button)
        image_buttons_layout.addStretch()
        
        right_layout.addLayout(image_buttons_layout)
        
        # 图片列表表格
        self.image_table = QTableWidget()
        self.image_table.setColumnCount(2)
        self.image_table.setHorizontalHeaderLabels(["图片名称", "路径/链接"])
        self.image_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.image_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.image_table.cellChanged.connect(self.on_image_changed)
        self.image_table.cellDoubleClicked.connect(self.on_image_table_double_clicked)
        right_layout.addWidget(self.image_table)
        
        # 使用说明
        tips_layout = QVBoxLayout()
        tips_label = QLabel("""
<b>使用说明:</b><br>
• 点击"添加图片"选择本地图片文件，系统会自动复制到项目目录<br>
• <b>图片名称在全局范围内必须唯一</b>，不允许在不同分类中有重复名称<br>
• 在提示词中包含图片名称，系统会自动添加对应的参考图<br>
• 建议每个提示词最多包含5张参考图<br>
• 支持本地图片（优先）和网络图片链接（兼容旧版本）
        """)
        tips_label.setWordWrap(True)
        tips_label.setStyleSheet("color: #666; background-color: #f8f9fa; padding: 10px; border-radius: 6px; font-size: 12px;")
        tips_layout.addWidget(tips_label)
        
        right_layout.addLayout(tips_layout)
        
        # 添加到分割器
        main_splitter.addWidget(left_widget)
        main_splitter.addWidget(right_widget)
        main_splitter.setSizes([200, 600])
        
        layout.addWidget(main_splitter)
        
        self.current_category = ""
        self.tab_widget.addTab(image_widget, "🖼️ 参考图库")
    
    def create_key_tab(self):
        """创建密钥库管理标签页"""
        key_widget = QWidget()
        layout = QVBoxLayout(key_widget)
        layout.setSpacing(16)
        layout.setContentsMargins(20, 20, 20, 20)
        
        # 顶部操作区域
        top_layout = QHBoxLayout()
        
        top_layout.addWidget(QLabel("密钥管理:"))
        
        self.new_key_button = QPushButton("➕ 新建密钥")
        self.edit_key_button = QPushButton("📝 编辑密钥")
        self.delete_key_button = QPushButton("🗑️ 删除密钥")
        
        self.new_key_button.clicked.connect(self.new_key)
        self.edit_key_button.clicked.connect(self.edit_key)
        self.delete_key_button.clicked.connect(self.delete_key)
        
        top_layout.addWidget(self.new_key_button)
        top_layout.addWidget(self.edit_key_button)
        top_layout.addWidget(self.delete_key_button)
        top_layout.addStretch()
        
        layout.addLayout(top_layout)
        
        # 主要内容区域
        main_splitter = QSplitter(Qt.Orientation.Horizontal)
        
        # 左侧：密钥列表
        left_widget = QWidget()
        left_layout = QVBoxLayout(left_widget)
        
        left_layout.addWidget(QLabel("密钥列表"))
        self.key_list = QListWidget()
        self.key_list.setMinimumWidth(220)
        self.key_list.currentItemChanged.connect(self.on_key_changed)
        left_layout.addWidget(self.key_list)
        
        # 右侧：密钥详情
        right_widget = QWidget()
        right_layout = QVBoxLayout(right_widget)
        
        # 密钥详情标题
        right_layout.addWidget(QLabel("密钥详情"))
        
        # 详情显示区域
        self.key_details_widget = QWidget()
        details_layout = QGridLayout(self.key_details_widget)
        
        # 密钥名称
        details_layout.addWidget(QLabel("名称:"), 0, 0)
        self.key_detail_name = QLabel("--")
        self.key_detail_name.setStyleSheet("font-weight: bold; color: #1976d2;")
        details_layout.addWidget(self.key_detail_name, 0, 1)
        
        # 密钥平台
        details_layout.addWidget(QLabel("平台:"), 1, 0)
        self.key_detail_platform = QLabel("--")
        details_layout.addWidget(self.key_detail_platform, 1, 1)
        
        # 密钥值（加密显示）
        details_layout.addWidget(QLabel("密钥:"), 2, 0)
        key_value_layout = QHBoxLayout()
        self.key_detail_value = QLabel("--")
        self.key_detail_value.setStyleSheet("font-family: monospace; background-color: #f5f5f5; padding: 5px; border-radius: 3px;")
        key_value_layout.addWidget(self.key_detail_value)
        
        self.toggle_key_detail_button = QPushButton("👁️")
        self.toggle_key_detail_button.setMaximumWidth(40)
        self.toggle_key_detail_button.clicked.connect(self.toggle_key_detail_visibility)
        key_value_layout.addWidget(self.toggle_key_detail_button)
        
        details_layout.addLayout(key_value_layout, 2, 1)
        
        # 创建时间
        details_layout.addWidget(QLabel("创建时间:"), 3, 0)
        self.key_detail_created = QLabel("--")
        details_layout.addWidget(self.key_detail_created, 3, 1)
        
        # 最后使用时间
        details_layout.addWidget(QLabel("最后使用:"), 4, 0)
        self.key_detail_last_used = QLabel("--")
        details_layout.addWidget(self.key_detail_last_used, 4, 1)
        
        right_layout.addWidget(self.key_details_widget)
        
        # 使用说明
        tips_layout = QVBoxLayout()
        tips_label = QLabel("""
<b>使用说明:</b><br>
• 点击"新建密钥"添加新的API密钥<br>
• 为每个密钥设置容易识别的名称<br>
• 在基础配置中可以快速切换密钥<br>
• 支持云雾AI、API易、apicore三个平台<br>
• 密钥会安全保存在本地配置文件中
        """)
        tips_label.setWordWrap(True)
        tips_label.setStyleSheet("color: #666; background-color: #f8f9fa; padding: 10px; border-radius: 6px; font-size: 12px;")
        tips_layout.addWidget(tips_label)
        
        right_layout.addLayout(tips_layout)
        right_layout.addStretch()
        
        # 添加到分割器
        main_splitter.addWidget(left_widget)
        main_splitter.addWidget(right_widget)
        main_splitter.setSizes([250, 550])
        
        layout.addWidget(main_splitter)
        
        # 初始化状态
        self.current_selected_key = ""
        self.key_detail_visible = False
        
        self.tab_widget.addTab(key_widget, "🔑 密钥库")
    

    
    def select_save_path(self):
        """选择保存路径"""
        path = QFileDialog.getExistingDirectory(self, "选择保存路径")
        if path:
            self.path_input.setText(path)
    
    def load_settings(self):
        """加载设置到界面"""
        # 基础配置
        self.thread_spin.setValue(self.thread_count)
        self.retry_spin.setValue(self.retry_count)
        self.path_input.setText(self.save_path)
        self.ratio_combo.setCurrentText(self.image_ratio)
        # 设置生成数量（索引从0开始，所以num_images-1）
        self.num_images_combo.setCurrentIndex(self.num_images - 1)
        
        # 风格库
        self.refresh_style_combo()
        self.refresh_style_list()
        if self.current_style and self.current_style in self.style_library:
            self.style_combo.setCurrentText(self.current_style)
            # 确保custom_style_content与选择的风格同步
            if not self.custom_style_content or self.custom_style_content.strip() == "":
                self.custom_style_content = self.style_library[self.current_style]['content']
        
        # 参考图
        self.refresh_category_list()
        
        # 密钥库
        self.refresh_key_list()
        self.refresh_key_selector()
    
    def accept_settings(self):
        """确定：保存设置并关闭"""
        if self.parent():
            # 更新主窗口的配置
            self.parent().thread_count = self.thread_spin.value()
            self.parent().retry_count = self.retry_spin.value()
            self.parent().save_path = self.path_input.text()
            self.parent().image_ratio = self.ratio_combo.currentText()
            # 保存生成数量（索引+1得到实际数量）
            self.parent().num_images = self.num_images_combo.currentIndex() + 1
            self.parent().style_library = self.style_library
            self.parent().category_links = self.category_links
            self.parent().current_style = self.current_style
            self.parent().custom_style_content = self.custom_style_content
            self.parent().key_library = self.key_library
            self.parent().current_key_name = self.current_key_name
            
            # 刷新主窗口界面
            self.parent().refresh_ui_after_settings()
            
            # 保存配置
            self.parent().save_config()
        
        # 关闭弹窗
        self.accept()
    
    # ========== 密钥库管理方法 ==========
    
    def refresh_key_list(self):
        """刷新密钥列表"""
        self.key_list.clear()
        for name, key_data in self.key_library.items():
            item = QListWidgetItem(name)
            platform = key_data.get('platform', '未知')
            last_used = key_data.get('last_used', '从未使用')
            item.setToolTip(f"平台: {platform}\n最后使用: {last_used}")
            
            # 如果是当前选中的密钥，高亮显示
            if name == self.current_key_name:
                item.setBackground(QColor("#e3f2fd"))
            
            self.key_list.addItem(item)
    
    def on_key_changed(self, current, previous):
        """密钥选择改变"""
        if current:
            key_name = current.text()
            self.current_selected_key = key_name
            self.load_key_details(key_name)
        else:
            self.current_selected_key = ""
            self.clear_key_details()
    
    def load_key_details(self, key_name):
        """加载密钥详情"""
        if key_name in self.key_library:
            key_data = self.key_library[key_name]
            self.key_detail_name.setText(key_data['name'])
            self.key_detail_platform.setText(key_data['platform'])
            
            # 默认隐藏密钥值
            self.key_detail_visible = False
            self.key_detail_value.setText("*" * 20)
            self.toggle_key_detail_button.setText("👁️")
            
            self.key_detail_created.setText(key_data.get('created_time', '未知'))
            self.key_detail_last_used.setText(key_data.get('last_used', '从未使用'))
    
    def clear_key_details(self):
        """清空密钥详情"""
        self.key_detail_name.setText("--")
        self.key_detail_platform.setText("--")
        self.key_detail_value.setText("--")
        self.key_detail_created.setText("--")
        self.key_detail_last_used.setText("--")
        self.toggle_key_detail_button.setText("👁️")
    
    def toggle_key_detail_visibility(self):
        """切换密钥详情显示/隐藏"""
        if not self.current_selected_key or self.current_selected_key not in self.key_library:
            return
        
        if self.key_detail_visible:
            self.key_detail_value.setText("*" * 20)
            self.toggle_key_detail_button.setText("👁️")
            self.key_detail_visible = False
        else:
            key_data = self.key_library[self.current_selected_key]
            self.key_detail_value.setText(key_data['api_key'])
            self.toggle_key_detail_button.setText("🙈")
            self.key_detail_visible = True
    
    def new_key(self):
        """新建密钥"""
        dialog = KeyEditDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            key_data = dialog.get_key_data()
            self.key_library[key_data['name']] = key_data
            self.refresh_key_list()
            self.refresh_key_selector()  # 同时刷新基础配置的密钥选择器
            # 选中新创建的密钥
            items = self.key_list.findItems(key_data['name'], Qt.MatchFlag.MatchExactly)
            if items:
                self.key_list.setCurrentItem(items[0])
    
    def edit_key(self):
        """编辑密钥"""
        if not self.current_selected_key:
            QMessageBox.warning(self, "提示", "请先选择要编辑的密钥")
            return
        
        key_data = self.key_library[self.current_selected_key]
        dialog = KeyEditDialog(self, key_data)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            new_key_data = dialog.get_key_data()
            
            # 如果名称改变了，需要删除旧的密钥
            if new_key_data['name'] != self.current_selected_key:
                del self.key_library[self.current_selected_key]
                # 如果当前使用的密钥名称改变了，需要更新current_key_name
                if self.current_key_name == self.current_selected_key:
                    self.current_key_name = new_key_data['name']
            
            self.key_library[new_key_data['name']] = new_key_data
            self.refresh_key_list()
            self.refresh_key_selector()  # 同时刷新基础配置的密钥选择器
            # 选中编辑后的密钥
            items = self.key_list.findItems(new_key_data['name'], Qt.MatchFlag.MatchExactly)
            if items:
                self.key_list.setCurrentItem(items[0])
    
    def delete_key(self):
        """删除密钥"""
        if not self.current_selected_key:
            QMessageBox.warning(self, "提示", "请先选择要删除的密钥")
            return
        
        reply = QMessageBox.question(
            self, 
            "确认删除", 
            f"确定要删除密钥 '{self.current_selected_key}' 吗？\n此操作不可撤销。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        
        if reply == QMessageBox.StandardButton.Yes:
            # 如果删除的是当前使用的密钥，清空当前密钥
            if self.current_key_name == self.current_selected_key:
                self.current_key_name = ""
            
            del self.key_library[self.current_selected_key]
            self.refresh_key_list()
            self.refresh_key_selector()  # 同时刷新基础配置的密钥选择器
            self.clear_key_details()
            self.current_selected_key = ""
    
    def refresh_key_selector(self):
        """刷新密钥选择下拉框"""
        self.key_selector_combo.blockSignals(True)
        self.key_selector_combo.clear()
        
        if not self.key_library:
            self.key_selector_combo.addItem("请先在密钥库中添加密钥...")
        else:
            self.key_selector_combo.addItem("-- 请选择密钥 --")
            # 添加所有密钥
            for key_name in self.key_library.keys():
                self.key_selector_combo.addItem(key_name)
        
        self.key_selector_combo.blockSignals(False)
        
        # 设置当前选中的密钥并更新显示
        if self.current_key_name and self.current_key_name in self.key_library:
            self.key_selector_combo.setCurrentText(self.current_key_name)
            self.update_key_display(self.current_key_name)
        else:
            self.clear_key_display()
    
    def on_key_selected(self, key_name):
        """密钥选择改变"""
        if key_name.startswith("请先在密钥库") or key_name.startswith("-- 请选择密钥"):
            self.current_key_name = ""
            self.clear_key_display()
        else:
            if key_name in self.key_library:
                key_data = self.key_library[key_name]
                self.current_key_name = key_name
                
                # 更新密钥显示
                self.update_key_display(key_name)
                
                # 更新最后使用时间
                key_data['last_used'] = time.strftime('%Y-%m-%d %H:%M:%S')
    
    def update_key_display(self, key_name):
        """更新密钥显示信息"""
        if key_name in self.key_library:
            key_data = self.key_library[key_name]
            self.current_platform_label.setText(key_data['platform'])
            self.current_last_used_label.setText(key_data.get('last_used', '从未使用'))
    
    def clear_key_display(self):
        """清空密钥显示信息"""
        self.current_platform_label.setText("--")
        self.current_last_used_label.setText("--")
    
    # ========== 参考图管理辅助方法 ==========
    
    def check_image_name_unique(self, name, exclude_category=None, exclude_name=None):
        """检查图片名称是否全局唯一"""
        for category, images in self.category_links.items():
            # 如果指定了排除的分类和名称（编辑时使用），则跳过
            if exclude_category and exclude_name and category == exclude_category:
                for img in images:
                    if img['name'] == exclude_name:
                        continue
                    if img['name'] == name:
                        return False, category
            else:
                for img in images:
                    if img['name'] == name:
                        return False, category
        return True, None
    
    def get_unique_image_name(self, base_name, exclude_category=None, exclude_name=None):
        """获取唯一的图片名称"""
        unique, _ = self.check_image_name_unique(base_name, exclude_category, exclude_name)
        if unique:
            return base_name
        
        # 如果名称重复，添加数字后缀
        counter = 1
        while True:
            new_name = f"{base_name}_{counter}"
            unique, _ = self.check_image_name_unique(new_name, exclude_category, exclude_name)
            if unique:
                return new_name
            counter += 1
    
    # ========== 风格库管理方法 ==========
    
    def refresh_style_combo(self):
        """刷新风格选择下拉框"""
        self.style_combo.blockSignals(True)
        self.style_combo.clear()
        self.style_combo.addItem("选择风格...")
        
        for style_name in self.style_library.keys():
            self.style_combo.addItem(style_name)
        
        self.style_combo.blockSignals(False)
        
        # 同步更新主界面的风格选择器（如果主窗口存在且有风格选择器）
        if self.parent() and hasattr(self.parent(), 'main_style_combo'):
            self.parent().refresh_main_style_combo()
    
    def refresh_style_list(self):
        """刷新风格列表"""
        self.style_list.clear()
        for name, style_data in self.style_library.items():
            item = QListWidgetItem(name)
            usage_count = style_data.get('usage_count', 0)
            item.setToolTip(f"使用次数: {usage_count}\n分类: {style_data.get('category', '未分类')}\n创建时间: {style_data.get('created_time', '未知')}")
            self.style_list.addItem(item)
    
    def on_style_changed(self, style_name):
        """风格选择改变时的处理"""
        if style_name == "选择风格..." or style_name == "":
            self.current_style = ""
            self.custom_style_content = ""  # 清空自定义风格内容
        else:
            if style_name in self.style_library:
                self.current_style = style_name
                # 重要：将选中的风格内容同步到custom_style_content
                self.custom_style_content = self.style_library[style_name]['content']
                # 在列表中选中对应项
                items = self.style_list.findItems(style_name, Qt.MatchFlag.MatchExactly)
                if items:
                    self.style_list.setCurrentItem(items[0])
    
    def on_style_list_changed(self, current, previous):
        """风格列表选择改变"""
        if current:
            style_name = current.text()
            if style_name in self.style_library:
                self.load_style_to_editor(style_name)
                self.current_style_name = style_name
                # 更新风格选择状态
                self.current_style = style_name
                self.custom_style_content = self.style_library[style_name]['content']
                # 同步到下拉框
                self.style_combo.blockSignals(True)
                self.style_combo.setCurrentText(style_name)
                self.style_combo.blockSignals(False)
        else:
            self.clear_style_editor()
            self.current_style_name = ""
            self.current_style = ""
            self.custom_style_content = ""
    
    def load_style_to_editor(self, style_name):
        """将风格加载到编辑器"""
        style_data = self.style_library[style_name]
        self.style_name_input.setText(style_name)
        self.style_content_edit.setPlainText(style_data['content'])
        self.update_style_char_count()
    
    def clear_style_editor(self):
        """清空风格编辑器"""
        self.style_name_input.clear()
        self.style_content_edit.clear()
        self.update_style_char_count()
    
    def update_style_char_count(self):
        """更新字符计数"""
        name_len = len(self.style_name_input.text())
        content_len = len(self.style_content_edit.toPlainText())
        self.style_char_count.setText(f"名称: {name_len} 字符 | 内容: {content_len} 字符")
    
    def on_style_content_changed(self):
        """风格内容改变时的处理"""
        # 实时更新custom_style_content，确保与编辑器内容同步
        self.custom_style_content = self.style_content_edit.toPlainText()
    
    def new_style(self):
        """新建风格"""
        new_name = self.generate_new_style_name()
        
        new_style = {
            'name': new_name,
            'content': '',
            'category': '自定义风格',
            'created_time': time.strftime('%Y-%m-%d %H:%M:%S'),
            'usage_count': 0
        }
        
        self.style_library[new_name] = new_style
        self.refresh_style_list()
        self.refresh_style_combo()
        
        items = self.style_list.findItems(new_name, Qt.MatchFlag.MatchExactly)
        if items:
            self.style_list.setCurrentItem(items[0])
    
    def generate_new_style_name(self):
        """生成新的风格名称"""
        base_name = "新风格"
        counter = 1
        new_name = base_name
        
        while new_name in self.style_library:
            new_name = f"{base_name}{counter}"
            counter += 1
        
        return new_name
    
    def copy_style(self):
        """复制当前选中的风格"""
        if not self.current_style_name:
            QMessageBox.warning(self, "提示", "请先选择要复制的风格")
            return
        
        original_style = self.style_library[self.current_style_name]
        copy_name = f"{self.current_style_name}_副本"
        counter = 1
        
        while copy_name in self.style_library:
            copy_name = f"{self.current_style_name}_副本{counter}"
            counter += 1
        
        copied_style = {
            'name': copy_name,
            'content': original_style['content'],
            'category': original_style['category'],
            'created_time': time.strftime('%Y-%m-%d %H:%M:%S'),
            'usage_count': 0
        }
        
        self.style_library[copy_name] = copied_style
        self.refresh_style_list()
        self.refresh_style_combo()
        
        items = self.style_list.findItems(copy_name, Qt.MatchFlag.MatchExactly)
        if items:
            self.style_list.setCurrentItem(items[0])
    
    def delete_style(self):
        """删除当前选中的风格"""
        if not self.current_style_name:
            QMessageBox.warning(self, "提示", "请先选择要删除的风格")
            return
        
        reply = QMessageBox.question(
            self, 
            "确认删除", 
            f"确定要删除风格 '{self.current_style_name}' 吗？\n此操作不可撤销。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        
        if reply == QMessageBox.StandardButton.Yes:
            del self.style_library[self.current_style_name]
            self.refresh_style_list()
            self.refresh_style_combo()
            self.clear_style_editor()
            self.current_style_name = ""
    
    def save_current_style(self):
        """保存当前编辑的风格"""
        new_name = self.style_name_input.text().strip()
        new_content = self.style_content_edit.toPlainText().strip()
        
        if not new_name:
            QMessageBox.warning(self, "错误", "风格名称不能为空！")
            return
        
        if not new_content:
            QMessageBox.warning(self, "错误", "风格内容不能为空！")
            return
        
        if new_name != self.current_style_name and new_name in self.style_library:
            QMessageBox.warning(self, "错误", f"风格名称 '{new_name}' 已存在！")
            return
        
        if self.current_style_name and new_name != self.current_style_name:
            old_data = self.style_library[self.current_style_name]
            del self.style_library[self.current_style_name]
            
            self.style_library[new_name] = {
                'name': new_name,
                'content': new_content,
                'category': old_data.get('category', '自定义风格'),
                'created_time': old_data.get('created_time', time.strftime('%Y-%m-%d %H:%M:%S')),
                'usage_count': old_data.get('usage_count', 0)
            }
        else:
            if self.current_style_name in self.style_library:
                self.style_library[self.current_style_name]['content'] = new_content
                if new_name != self.current_style_name:
                    self.style_library[self.current_style_name]['name'] = new_name
            else:
                self.style_library[new_name] = {
                    'name': new_name,
                    'content': new_content,
                    'category': '自定义风格',
                    'created_time': time.strftime('%Y-%m-%d %H:%M:%S'),
                    'usage_count': 0
                }
        
        self.current_style_name = new_name
        self.refresh_style_list()
        self.refresh_style_combo()
        
        items = self.style_list.findItems(new_name, Qt.MatchFlag.MatchExactly)
        if items:
            self.style_list.setCurrentItem(items[0])
        
        QMessageBox.information(self, "成功", f"风格 '{new_name}' 已保存！")
    
    def import_styles(self):
        """从文件导入风格"""
        file_path, _ = QFileDialog.getOpenFileName(
            self, 
            "导入风格文件", 
            "", 
            "JSON Files (*.json);;All Files (*)"
        )
        
        if file_path:
            try:
                with open(file_path, 'r', encoding='utf-8') as f:
                    imported_data = json.load(f)
                
                imported_count = 0
                for name, style_data in imported_data.items():
                    final_name = name
                    counter = 1
                    while final_name in self.style_library:
                        final_name = f"{name}_导入{counter}"
                        counter += 1
                    
                    self.style_library[final_name] = style_data
                    imported_count += 1
                
                self.refresh_style_list()
                self.refresh_style_combo()
                QMessageBox.information(self, "导入成功", f"成功导入 {imported_count} 个风格")
                
            except Exception as e:
                QMessageBox.critical(self, "导入失败", f"导入风格失败: {str(e)}")
    
    def export_styles(self):
        """导出风格到文件"""
        if not self.style_library:
            QMessageBox.warning(self, "提示", "没有可导出的风格")
            return
        
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "导出风格文件",
            f"sora_styles_{time.strftime('%Y%m%d_%H%M%S')}.json",
            "JSON Files (*.json);;All Files (*)"
        )
        
        if file_path:
            try:
                with open(file_path, 'w', encoding='utf-8') as f:
                    json.dump(self.style_library, f, indent=2, ensure_ascii=False)
                
                QMessageBox.information(self, "导出成功", f"已导出 {len(self.style_library)} 个风格到:\n{file_path}")
                
            except Exception as e:
                QMessageBox.critical(self, "导出失败", f"导出风格失败: {str(e)}")
    
    def reset_default_styles(self):
        """重置为默认风格"""
        reply = QMessageBox.question(
            self,
            "确认重置",
            "确定要重置为默认风格库吗？\n这将清除所有自定义风格！",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        
        if reply == QMessageBox.StandardButton.Yes:
            self.style_library = {
                '超写实风格': {
                    'name': '超写实风格',
                    'content': '极致的超写实主义照片风格，画面呈现出顶级数码单反相机（如佳能EOS R5）搭配高质量定焦镜头（如85mm f/1.2）的拍摄效果。明亮、均匀，光影过渡微妙且真实，无明显阴影。绝对真实的全彩照片，无任何色彩滤镜。色彩如同在D65标准光源环境下拍摄，白平衡极其精准，所见即所得。色彩干净通透，类似于现代商业广告摄影风格。严禁任何形式的棕褐色调、复古滤镜或暖黄色偏色。画面高度细腻，细节极其丰富，达到8K分辨率的视觉效果。追求极致的清晰度和纹理表现，所有物体的材质质感都应逼真呈现，无噪点，无失真。',
                    'category': '摄影风格',
                    'created_time': '2024-01-01 12:00:00',
                    'usage_count': 0
                },
                '动漫风格': {
                    'name': '动漫风格',
                    'content': '二次元动漫风格，色彩鲜艳饱满，线条清晰，具有典型的日式动漫美学特征。人物造型精致，表情生动，背景细腻。',
                    'category': '插画风格',
                    'created_time': '2024-01-01 12:01:00',
                    'usage_count': 0
                },
                '油画风格': {
                    'name': '油画风格',
                    'content': '经典油画艺术风格，笔触丰富，色彩层次分明，具有厚重的质感和艺术气息。光影效果自然，构图典雅。',
                    'category': '艺术风格',
                    'created_time': '2024-01-01 12:02:00',
                    'usage_count': 0
                }
            }
            
            self.refresh_style_list()
            self.refresh_style_combo()
            self.clear_style_editor()
            self.current_style_name = ""
            
            QMessageBox.information(self, "重置完成", "已重置为默认风格库")
    
    # ========== 参考图管理方法 ==========
    
    def refresh_category_list(self):
        """刷新分类列表"""
        self.category_list.clear()
        for category in self.category_links.keys():
            item = QListWidgetItem(category)
            image_count = len(self.category_links[category])
            item.setToolTip(f"图片数量: {image_count}")
            self.category_list.addItem(item)
    
    def on_category_changed(self, current, previous):
        """分类选择改变"""
        if current:
            category_name = current.text()
            self.current_category = category_name
            self.load_images_to_table(category_name)
        else:
            self.clear_image_table()
            self.current_category = ""
    
    def load_images_to_table(self, category_name):
        """将图片加载到表格"""
        images = self.category_links.get(category_name, [])
        self.image_table.setRowCount(len(images))
        
        self.image_table.blockSignals(True)
        for row, image in enumerate(images):
            name_item = QTableWidgetItem(image.get('name', ''))
            self.image_table.setItem(row, 0, name_item)
            
            # 显示路径或URL
            if 'path' in image and image['path']:
                # 本地图片，显示路径
                path_item = QTableWidgetItem(image['path'])
                path_item.setToolTip(f"本地图片: {image['path']}")
            else:
                # 网络图片，显示URL
                path_item = QTableWidgetItem(image.get('url', ''))
                path_item.setToolTip(f"网络图片: {image.get('url', '')}")
            
            self.image_table.setItem(row, 1, path_item)
        self.image_table.blockSignals(False)
    
    def clear_image_table(self):
        """清空图片表格"""
        self.image_table.setRowCount(0)
    
    def new_category(self):
        """新建分类"""
        name, ok = QInputDialog.getText(self, "新建分类", "请输入分类名称:")
        if ok and name and name not in self.category_links:
            # 创建分类配置
            self.category_links[name] = []
            # 创建分类目录
            create_category_directory(name)
            self.refresh_category_list()
            items = self.category_list.findItems(name, Qt.MatchFlag.MatchExactly)
            if items:
                self.category_list.setCurrentItem(items[0])
            logging.info(f"创建新分类: {name}")
        elif ok and name in self.category_links:
            QMessageBox.warning(self, "错误", "分类名称已存在！")
    
    def rename_category(self):
        """重命名当前分类"""
        if not self.current_category:
            QMessageBox.warning(self, "提示", "请先选择要重命名的分类")
            return
            
        name, ok = QInputDialog.getText(self, "重命名分类", "请输入新名称:", text=self.current_category)
        if ok and name and name != self.current_category:
            if name in self.category_links:
                QMessageBox.warning(self, "错误", "分类名称已存在！")
                return
            
            # 更新配置
            old_category = self.current_category
            self.category_links[name] = self.category_links.pop(self.current_category)
            
            # 重命名目录
            rename_category_directory(old_category, name)
            
            # 更新图片路径（如果有本地图片的话）
            for image in self.category_links[name]:
                if 'path' in image and image['path'].startswith(f"images/{old_category}/"):
                    image['path'] = image['path'].replace(f"images/{old_category}/", f"images/{name}/")
            
            self.current_category = name
            self.refresh_category_list()
            
            items = self.category_list.findItems(name, Qt.MatchFlag.MatchExactly)
            if items:
                self.category_list.setCurrentItem(items[0])
            
            logging.info(f"重命名分类: {old_category} -> {name}")
    
    def delete_category(self):
        """删除当前选中的分类"""
        if not self.current_category:
            QMessageBox.warning(self, "提示", "请先选择要删除的分类")
            return
        
        reply = QMessageBox.question(
            self, 
            "确认删除", 
            f"确定要删除分类 '{self.current_category}' 吗？\n此操作会删除分类目录下的所有图片文件，不可撤销。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        
        if reply == QMessageBox.StandardButton.Yes:
            # 删除目录及其内容
            delete_category_directory(self.current_category)
            # 删除配置
            del self.category_links[self.current_category]
            self.refresh_category_list()
            self.clear_image_table()
            logging.info(f"删除分类: {self.current_category}")
            self.current_category = ""
    
    def add_image(self):
        """添加图片"""
        if not self.current_category:
            QMessageBox.warning(self, "提示", "请先选择分类")
            return
        
        # 弹出文件选择对话框
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "选择图片文件",
            "",
            "图片文件 (*.png *.jpg *.jpeg *.gif *.bmp *.webp);;所有文件 (*)"
        )
        
        if file_path:
            # 获取图片名称（用户可以修改）
            default_name = Path(file_path).stem
            
            while True:
                name, ok = QInputDialog.getText(
                    self, 
                    "输入图片名称", 
                    "请输入图片名称（用于在提示词中引用）:\n注意：图片名称在全局范围内必须唯一",
                    text=default_name
                )
                
                if not ok:
                    return
                    
                if not name.strip():
                    QMessageBox.warning(self, "提示", "图片名称不能为空")
                    continue
                
                name = name.strip()
                
                # 检查名称是否全局唯一
                unique, existing_category = self.check_image_name_unique(name)
                if not unique:
                    reply = QMessageBox.question(
                        self, 
                        "名称重复", 
                        f"图片名称 '{name}' 已存在于分类 '{existing_category}' 中。\n\n"
                        f"是否使用建议的唯一名称 '{self.get_unique_image_name(name)}' ？",
                        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel,
                        QMessageBox.StandardButton.Yes
                    )
                    
                    if reply == QMessageBox.StandardButton.Yes:
                        name = self.get_unique_image_name(name)
                        break
                    elif reply == QMessageBox.StandardButton.No:
                        default_name = name  # 保持用户输入的名称作为下次的默认值
                        continue
                    else:  # Cancel
                        return
                else:
                    break
            
            try:
                # 复制图片到分类目录
                relative_path = copy_image_to_category(file_path, self.current_category, name)
                
                # 添加到配置中
                images = self.category_links[self.current_category]
                images.append({
                    'name': name,
                    'path': relative_path,
                    'url': ''  # 保留URL字段以兼容旧版本
                })
                
                self.load_images_to_table(self.current_category)
                QMessageBox.information(self, "成功", f"图片 '{name}' 已添加到分类 '{self.current_category}'")
                
            except Exception as e:
                QMessageBox.critical(self, "错误", f"添加图片失败: {str(e)}")
                logging.error(f"添加图片失败: {e}")
    
    def delete_image(self):
        """删除选中的图片"""
        if not self.current_category:
            QMessageBox.warning(self, "提示", "请先选择分类")
            return
        
        selected_rows = set(idx.row() for idx in self.image_table.selectedIndexes())
        if not selected_rows:
            QMessageBox.warning(self, "提示", "请先选择要删除的图片")
            return
        
        reply = QMessageBox.question(
            self,
            "确认删除",
            f"确定要删除选中的 {len(selected_rows)} 张图片吗？\n此操作会删除本地图片文件，不可撤销。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        
        if reply == QMessageBox.StandardButton.Yes:
            images = self.category_links[self.current_category]
            deleted_count = 0
            
            for row in sorted(selected_rows, reverse=True):
                if 0 <= row < len(images):
                    image = images[row]
                    
                    # 删除本地文件（如果存在path字段）
                    if 'path' in image and image['path']:
                        local_path = APP_PATH / image['path']
                        if local_path.exists():
                            try:
                                local_path.unlink()
                                logging.info(f"删除本地图片文件: {local_path}")
                            except Exception as e:
                                logging.error(f"删除本地图片文件失败: {e}")
                    
                    # 从配置中删除
                    images.pop(row)
                    deleted_count += 1
            
            self.load_images_to_table(self.current_category)
            if deleted_count > 0:
                QMessageBox.information(self, "删除完成", f"已删除 {deleted_count} 张图片")
    
    def on_image_changed(self, row, column):
        """图片信息改变时"""
        if not self.current_category:
            return
        
        images = self.category_links[self.current_category]
        if 0 <= row < len(images):
            name = self.image_table.item(row, 0).text() if self.image_table.item(row, 0) else ''
            path_or_url = self.image_table.item(row, 1).text() if self.image_table.item(row, 1) else ''
            
            # 如果修改的是名称列（column 0），需要检查唯一性
            if column == 0 and name.strip():
                old_name = images[row]['name']
                new_name = name.strip()
                
                # 如果名称确实改变了，检查全局唯一性
                if new_name != old_name:
                    unique, existing_category = self.check_image_name_unique(new_name, self.current_category, old_name)
                    if not unique:
                        QMessageBox.warning(
                            self, 
                            "名称重复", 
                            f"图片名称 '{new_name}' 已存在于分类 '{existing_category}' 中。\n"
                            f"图片名称在全局范围内必须唯一。"
                        )
                        # 恢复原名称
                        self.image_table.item(row, 0).setText(old_name)
                        return
            
            # 如果是路径格式（以images/开头），更新path字段；否则更新url字段
            if path_or_url.startswith('images/'):
                images[row] = {'name': name, 'path': path_or_url, 'url': images[row].get('url', '')}
            else:
                images[row] = {'name': name, 'url': path_or_url, 'path': images[row].get('path', '')}
    
    def on_image_table_double_clicked(self, row, column):
        """图片表格双击事件 - 预览图片"""
        if not self.current_category:
            return
        
        images = self.category_links[self.current_category]
        if 0 <= row < len(images):
            image = images[row]
            image_name = image.get('name', '')
            
            if 'path' in image and image['path']:
                # 本地图片预览
                local_path = APP_PATH / image['path']
                if local_path.exists():
                    self.show_image_preview(image_name, str(local_path), is_local=True)
                else:
                    QMessageBox.warning(self, "文件不存在", f"本地图片文件不存在:\n{local_path}")
            elif 'url' in image and image['url']:
                # 网络图片预览（显示URL信息）
                self.show_image_preview(image_name, image['url'], is_local=False)
            else:
                QMessageBox.information(self, "提示", "该图片没有有效的路径或链接")
    
    def show_image_preview(self, image_name, path_or_url, is_local=True):
        """显示图片预览对话框"""
        dialog = QDialog(self)
        dialog.setWindowTitle(f"图片预览 - {image_name}")
        dialog.resize(600, 500)
        
        layout = QVBoxLayout(dialog)
        
        # 图片显示区域
        image_label = QLabel()
        image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        image_label.setStyleSheet("border: 1px solid #ddd; background-color: #f9f9f9;")
        image_label.setMinimumSize(500, 400)
        
        if is_local:
            # 本地图片
            try:
                pixmap = QPixmap(path_or_url)
                if not pixmap.isNull():
                    # 缩放图片以适应显示区域
                    scaled_pixmap = pixmap.scaled(
                        480, 380,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation
                    )
                    image_label.setPixmap(scaled_pixmap)
                else:
                    image_label.setText("无法加载图片")
            except Exception as e:
                image_label.setText(f"加载图片失败:\n{str(e)}")
        else:
            # 网络图片显示链接信息
            image_label.setText(f"网络图片:\n{path_or_url}\n\n(双击此区域在浏览器中打开)")
            image_label.setWordWrap(True)
            image_label.mousePressEvent = lambda event: self.open_url_in_browser(path_or_url)
            image_label.setStyleSheet("border: 1px solid #ddd; background-color: #f0f8ff; padding: 20px; cursor: pointer;")
        
        layout.addWidget(image_label)
        
        # 信息标签
        info_label = QLabel(f"图片名称: {image_name}\n路径: {path_or_url}")
        info_label.setStyleSheet("color: #666; font-size: 12px; padding: 10px;")
        info_label.setWordWrap(True)
        layout.addWidget(info_label)
        
        # 关闭按钮
        close_button = QPushButton("关闭")
        close_button.clicked.connect(dialog.close)
        layout.addWidget(close_button)
        
        dialog.exec()
    
    def open_url_in_browser(self, url):
        """在浏览器中打开URL"""
        try:
            import webbrowser
            webbrowser.open(url)
        except Exception as e:
            QMessageBox.warning(self, "错误", f"无法打开链接: {str(e)}")

class PromptEditDialog(QDialog):
    """提示词编辑对话框"""
    
    def __init__(self, prompt_text, prompt_number, parent=None):
        super().__init__(parent)
        self.prompt_text = prompt_text
        self.prompt_number = prompt_number
        self.setWindowTitle(f"编辑提示词 - 编号: {prompt_number}")
        self.setModal(True)
        self.resize(700, 500)
        self.setMinimumSize(600, 400)
        
        # 设置窗口居中
        self.center_on_screen()
        
        self.setup_ui()
        
        # 设置样式
        self.setStyleSheet("""
            QDialog {
                background-color: #f5f5f5;
            }
            QTextEdit {
                border: 2px solid #ddd;
                border-radius: 8px;
                padding: 12px;
                font-size: 14px;
                background-color: white;
                line-height: 1.5;
            }
            QTextEdit:focus {
                border-color: #1976d2;
            }
            QPushButton {
                padding: 10px 20px;
                font-size: 14px;
                font-weight: bold;
                border-radius: 6px;
            }
            QPushButton#confirm {
                background-color: #4caf50;
                color: white;
                border: none;
            }
            QPushButton#confirm:hover {
                background-color: #45a049;
            }
            QPushButton#cancel {
                background-color: #f44336;
                color: white;
                border: none;
            }
            QPushButton#cancel:hover {
                background-color: #da190b;
            }
        """)
    
    def center_on_screen(self):
        """将对话框居中显示"""
        if self.parent():
            parent_geometry = self.parent().geometry()
            x = parent_geometry.x() + (parent_geometry.width() - self.width()) // 2
            y = parent_geometry.y() + (parent_geometry.height() - self.height()) // 2
            self.move(x, y)
    
    def setup_ui(self):
        """设置UI界面"""
        layout = QVBoxLayout(self)
        layout.setSpacing(16)
        layout.setContentsMargins(20, 20, 20, 20)
        
        # 标题和说明
        title_label = QLabel(f"📝 编辑提示词 (编号: {self.prompt_number})")
        title_label.setStyleSheet("font-size: 18px; font-weight: bold; color: #333; margin-bottom: 10px;")
        layout.addWidget(title_label)
        
        # 提示信息
        hint_label = QLabel("💡 在下方文本框中编辑您的提示词，支持多行文本和换行。")
        hint_label.setStyleSheet("color: #666; font-size: 12px; margin-bottom: 10px;")
        layout.addWidget(hint_label)
        
        # 文本编辑区域
        self.text_edit = QPlainTextEdit()
        self.text_edit.setPlainText(self.prompt_text)
        self.text_edit.setPlaceholderText("请输入您的提示词内容...")
        
        # 设置字体
        font = QFont()
        font.setFamily("Microsoft YaHei")
        font.setPointSize(11)
        self.text_edit.setFont(font)
        
        layout.addWidget(self.text_edit)
        
        # 字符计数标签
        self.char_count_label = QLabel()
        self.char_count_label.setStyleSheet("color: #666; font-size: 12px;")
        self.update_char_count()
        layout.addWidget(self.char_count_label)
        
        # 连接文本变化事件
        self.text_edit.textChanged.connect(self.update_char_count)
        
        # 按钮区域
        button_layout = QHBoxLayout()
        button_layout.addStretch()
        
        # 取消按钮
        cancel_button = QPushButton("❌ 取消")
        cancel_button.setObjectName("cancel")
        cancel_button.clicked.connect(self.reject)
        button_layout.addWidget(cancel_button)
        
        # 确认按钮
        confirm_button = QPushButton("✅ 确认保存")
        confirm_button.setObjectName("confirm")
        confirm_button.clicked.connect(self.accept)
        confirm_button.setDefault(True)  # 设置为默认按钮
        button_layout.addWidget(confirm_button)
        
        layout.addLayout(button_layout)
        
        # 设置焦点到文本编辑框
        self.text_edit.setFocus()
        
        # 选中所有文本，方便编辑
        self.text_edit.selectAll()
        
        # 添加快捷键支持
        from PyQt6.QtGui import QShortcut, QKeySequence
        
        # Ctrl+S 保存
        save_shortcut = QShortcut(QKeySequence("Ctrl+S"), self)
        save_shortcut.activated.connect(self.accept)
        
        # Esc 取消
        cancel_shortcut = QShortcut(QKeySequence("Esc"), self)
        cancel_shortcut.activated.connect(self.reject)
    
    def update_char_count(self):
        """更新字符计数"""
        text = self.text_edit.toPlainText()
        char_count = len(text)
        line_count = len(text.split('\n'))
        self.char_count_label.setText(f"📊 字符数: {char_count} | 行数: {line_count}")
    
    def get_text(self):
        """获取编辑后的文本"""
        return self.text_edit.toPlainText().strip()

class ImageViewDialog(QDialog):
    """图片查看对话框"""
    
    def __init__(self, image_number, prompt_text, save_path, parent=None, actual_filename=None):
        super().__init__(parent)
        self.image_number = image_number
        self.prompt_text = prompt_text
        self.save_path = save_path
        self.actual_filename = actual_filename
        self.setWindowTitle(f"图片预览 - {prompt_text[:30]}...")
        self.setModal(True)
        self.resize(800, 600)
        
        layout = QVBoxLayout(self)
        
        # 图片显示区域
        self.image_label = QLabel()
        self.image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image_label.setStyleSheet("border: 1px solid #ddd; background-color: #f9f9f9;")
        self.image_label.setText("正在加载图片...")
        
        layout.addWidget(self.image_label)
        
        # 底部信息和按钮
        info_layout = QHBoxLayout()
        
        info_label = QLabel(f"提示词: {prompt_text}")
        info_label.setWordWrap(True)
        info_label.setStyleSheet("color: #666; font-size: 12px;")
        info_layout.addWidget(info_label)
        
        info_layout.addStretch()
        
        close_button = QPushButton("关闭")
        close_button.clicked.connect(self.close)
        info_layout.addWidget(close_button)
        
        layout.addLayout(info_layout)
        
        # 加载图片
        self.load_image()
    
    def load_image(self):
        """从本地文件加载并显示图片"""
        try:
            # 检查保存路径
            if not self.save_path:
                self.image_label.setText("保存路径未设置")
                return
            
            # 直接使用基础文件名
            filename = f"{self.image_number}.png"
            file_path = os.path.join(self.save_path, filename)
            
            # 检查文件是否存在
            if not os.path.exists(file_path):
                self.image_label.setText(f"本地图片文件不存在:\n{filename}")
                return
            
            # 从本地文件加载图片
            pixmap = QPixmap(file_path)
            
            if not pixmap.isNull():
                # 缩放图片以适应窗口，保持比例
                scaled_pixmap = pixmap.scaled(
                    self.image_label.size() - QSize(20, 20),
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation
                )
                self.image_label.setPixmap(scaled_pixmap)
            else:
                self.image_label.setText("图片文件格式错误")
                
        except Exception as e:
            self.image_label.setText(f"本地图片加载失败:\n{str(e)}")
    
    def find_actual_image_file(self, image_number, save_path):
        """查找实际的图片文件名"""
        import os
        
        # 只查找基础文件名
        base_filename = f"{image_number}.png"
        base_file_path = os.path.join(save_path, base_filename)
        
        # 检查基础文件名是否存在
        if os.path.exists(base_file_path):
            return base_filename
        
        return None

class PromptTableDelegate(QStyledItemDelegate):
    """自定义表格委托，处理编辑和显示"""
    
    def __init__(self, parent=None):
        super().__init__(parent)
    
    def createEditor(self, parent, option, index):
        """创建编辑器"""
        if index.column() == 0:  # 编号列，允许直接编辑
            editor = QLineEdit(parent)
            editor.setStyleSheet("""
                QLineEdit {
                    border: 2px solid #1976d2;
                    border-radius: 4px;
                    padding: 4px;
                    background-color: white;
                }
            """)
            return editor
        elif index.column() == 1:  # 提示词列，禁用编辑（使用双击对话框）
            return None  # 返回None禁用编辑
        return super().createEditor(parent, option, index)
    
    def setEditorData(self, editor, index):
        """设置编辑器数据"""
        value = index.model().data(index, Qt.ItemDataRole.EditRole)
        if isinstance(editor, QLineEdit):
            editor.setText(str(value))
            editor.selectAll()
        else:
            super().setEditorData(editor, index)
    
    def setModelData(self, editor, model, index):
        """将编辑器数据设置回模型"""
        if isinstance(editor, QLineEdit):
            # 移除首尾空白字符
            text = editor.text().strip()
            model.setData(index, text, Qt.ItemDataRole.EditRole)
        else:
            super().setModelData(editor, model, index)
    
    def paint(self, painter, option, index):
        """自定义绘制，支持换行显示"""
        if index.column() == 1:  # 提示词列
            text = index.data(Qt.ItemDataRole.DisplayRole)
            if text:
                # 设置绘制区域
                rect = option.rect
                rect.adjust(8, 5, -8, -5)  # 添加一些边距
                
                # 设置字体和颜色
                painter.setFont(option.font)
                painter.setPen(option.palette.color(QPalette.ColorRole.Text))
                
                # 如果选中，设置选中样式
                if option.state & QStyle.StateFlag.State_Selected:
                    painter.fillRect(option.rect, option.palette.color(QPalette.ColorRole.Highlight))
                    painter.setPen(option.palette.color(QPalette.ColorRole.HighlightedText))
                
                # 绘制文本，支持换行和换行符
                painter.drawText(rect, Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft, text)
                return
        
        # 其他列使用默认绘制
        super().paint(painter, option, index)
    
    def sizeHint(self, option, index):
        """计算单元格大小提示"""
        if index.column() == 1:  # 提示词列
            text = index.data(Qt.ItemDataRole.DisplayRole)
            if text:
                # 计算文本需要的高度
                font_metrics = option.fontMetrics
                # 获取列宽
                column_width = 300  # 默认宽度，实际会由表格调整
                if hasattr(option, 'rect'):
                    column_width = option.rect.width() - 10  # 减去边距
                
                # 计算换行后的高度
                text_rect = font_metrics.boundingRect(0, 0, column_width, 0, Qt.TextFlag.TextWordWrap, text)
                height = max(200, text_rect.height() + 20)  # 最小200像素，与图片行高保持一致
                return QSize(column_width, height)
        
        return super().sizeHint(option, index)

class MainWindow(QMainWindow):
    # 定义信号（必须在类级别定义）
    download_complete_signal = pyqtSignal(str, str)  # 提示词, 文件名
    download_failed_signal = pyqtSignal(str, str)  # 提示词, 错误信息
    
    def __init__(self):
        super().__init__()
        self._init_done = False
        self.setWindowTitle("Sora API 批量生图工具 V3.4")
        self.resize(1200, 800)
        self.setMinimumSize(1000, 600)
        
        # 配置变量
        self.api_key = ""
        self.api_platform = "云雾"
        self.thread_count = 5
        self.retry_count = 3
        self.save_path = ""
        self.image_ratio = "3:2"
        self.num_images = 2  # 默认生成2张图片
        self.style_library = {}
        self.category_links = {}
        self.current_style = ""
        self.custom_style_content = ""
        
        # 密钥库相关变量
        self.key_library = {}  # 存储所有密钥 {name: {name, api_key, platform, created_time, last_used}}
        self.current_key_name = ""  # 当前选中的密钥名称
        
        # 添加计数器变量
        self.total_images = 0
        self.completed_images = 0
        
        # 提示词数据存储
        self.prompt_table_data = []  # [{number, prompt, status, image_url, error_msg}]
        
        # 生成控制状态
        self.generation_paused = False  # 生成是否暂停
        self.pending_generation_tasks = []  # 待生成的任务列表
        
        # 连接信号到槽函数
        self.download_complete_signal.connect(self.mark_download_complete)
        self.download_failed_signal.connect(self.mark_download_failed)
        
        # 设置现代化样式
        self.setup_modern_style()
        
        # 创建主窗口
        self.setup_ui()
        
        # 初始化异步任务管理
        self.async_tasks = set()  # 存储当前运行的异步任务
        self.max_concurrent_tasks = self.thread_count  # 最大并发任务数
        self.semaphore = None  # 并发控制信号量，将在需要时创建
        
        # 存储提示词和编号的对应关系
        self.prompt_numbers = {}
        
        # 检查并自动生成默认配置文件
        self.check_default_config()
        
        # 加载配置
        self.load_config()
        
        # 确保图片目录存在
        ensure_images_directory()
        
        # 为现有分类创建目录（兼容旧版本）
        for category_name in self.category_links.keys():
            create_category_directory(category_name)
        
        # 存储生成的图片信息
        self.generated_images = {}
        
        self._init_done = True
        
        # 确保主界面风格选择器显示正确的当前风格
        if hasattr(self, 'main_style_combo'):
            self.refresh_main_style_combo()
        
        # 创建状态更新定时器，每秒更新一次线程池状态
        self.status_timer = QTimer()
        self.status_timer.timeout.connect(self.update_thread_status)
        self.status_timer.start(1000)  # 每1000毫秒(1秒)更新一次
        
    def setup_modern_style(self):
        """设置现代化样式"""
        self.setStyleSheet("""
            QMainWindow {
                background-color: #f5f5f5;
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
            
            QLineEdit, QComboBox, QSpinBox {
                padding: 8px;
                border: 1px solid #ddd;
                border-radius: 4px;
                background-color: white;
            }
            
            QLineEdit:focus, QComboBox:focus {
                border-color: #1976d2;
            }
            
            QListWidget {
                border: 1px solid #ddd;
                border-radius: 4px;
                background-color: white;
            }
            
            QListWidget::item {
                padding: 8px;
                border-bottom: 1px solid #eee;
            }
            
            QListWidget::item:selected {
                background-color: #e3f2fd;
                color: #1976d2;
            }
            
            QTableWidget {
                border: 1px solid #ddd;
                border-radius: 4px;
                background-color: white;
                gridline-color: #eee;
                selection-background-color: #e9ecef;
                selection-color: black;
            }
            
            QTableWidget::item {
                padding: 8px;
                border: none;
            }
            
            QTableWidget::item:selected {
                background-color: #e9ecef;
                color: black;
                border: none;
            }
            
            QTableWidget::item:focus {
                background-color: #e9ecef;
                border: none;
                outline: none;
            }
            
            QTextEdit, QPlainTextEdit {
                border: 1px solid #ddd;
                border-radius: 4px;
                background-color: white;
                padding: 8px;
            }
        """)
    
    def setup_ui(self):
        """设置优化后的UI布局"""
        main_widget = QWidget()
        self.setCentralWidget(main_widget)
        
        main_layout = QVBoxLayout(main_widget)
        main_layout.setSpacing(16)
        main_layout.setContentsMargins(16, 16, 16, 16)
        
        # 顶部工具栏
        self.create_toolbar(main_layout)
        
        # 主要内容区域
        self.create_main_content(main_layout)
        
        # 生成控制区域
        self.create_generation_card(main_layout)
    
    def create_toolbar(self, parent_layout):
        """创建顶部工具栏"""
        toolbar_layout = QHBoxLayout()
        
        # 左侧标题
        title_label = QLabel("🚀 Sora 批量生图工具")
        title_label.setStyleSheet("font-size: 18px; font-weight: bold; color: #333; padding: 8px;")
        toolbar_layout.addWidget(title_label)
        
        toolbar_layout.addStretch()
        
        # 右侧工具按钮
        # 视频处理按钮
        if VIDEO_PROCESSOR_AVAILABLE:
            self.video_button = QPushButton("🎬 视频处理")
            self.video_button.setStyleSheet("""
                QPushButton {
                    background-color: #7c4dff;
                    font-size: 14px;
                    padding: 10px 20px;
                }
                QPushButton:hover {
                    background-color: #651fff;
                }
            """)
            self.video_button.clicked.connect(self.open_video_processor)
            toolbar_layout.addWidget(self.video_button)
        
        # 角色库管理按钮
        if CHARACTER_LIBRARY_AVAILABLE:
            self.character_button = QPushButton("📚 角色库")
            self.character_button.setStyleSheet("""
                QPushButton {
                    background-color: #ff9800;
                    font-size: 14px;
                    padding: 10px 20px;
                }
                QPushButton:hover {
                    background-color: #f57c00;
                }
            """)
            self.character_button.clicked.connect(self.open_character_manager)
            toolbar_layout.addWidget(self.character_button)
        
        # TXT文本导入按钮
        self.txt_import_button = QPushButton("📄 导入TXT")
        self.txt_import_button.setStyleSheet("""
            QPushButton {
                background-color: #4caf50;
                font-size: 14px;
                padding: 10px 20px;
            }
            QPushButton:hover {
                background-color: #45a049;
            }
        """)
        self.txt_import_button.clicked.connect(self.import_txt_file)
        toolbar_layout.addWidget(self.txt_import_button)
        
        self.settings_button = QPushButton("⚙️ 设置中心")
        self.settings_button.setStyleSheet("""
            QPushButton {
                background-color: #424242;
                font-size: 14px;
                padding: 10px 20px;
            }
            QPushButton:hover {
                background-color: #616161;
            }
        """)
        self.settings_button.clicked.connect(self.open_settings)
        toolbar_layout.addWidget(self.settings_button)
        
        # 快捷状态显示
        self.quick_status_label = QLabel("API平台: 云雾 | 线程: 5 | 保存路径: 未设置")
        self.quick_status_label.setStyleSheet("color: #666; font-size: 12px; padding: 8px;")
        toolbar_layout.addWidget(self.quick_status_label)
        
        parent_layout.addLayout(toolbar_layout)
    
    def create_main_content(self, parent_layout):
        """创建主要内容区域"""
        main_card = QGroupBox("📝 提示词管理与生成")
        parent_layout.addWidget(main_card)
        
        layout = QVBoxLayout(main_card)
        
        # 顶部操作按钮
        button_layout = QHBoxLayout()
        
        self.import_csv_button = QPushButton("📁 导入CSV文件")
        self.import_csv_button.clicked.connect(self.import_csv)
        button_layout.addWidget(self.import_csv_button)
        
        self.add_prompt_button = QPushButton("➕ 添加提示词")
        self.add_prompt_button.clicked.connect(self.add_prompt)
        button_layout.addWidget(self.add_prompt_button)
        
        # 批量自动匹配按钮（新增）
        if SMART_MATCHER_AVAILABLE and CHARACTER_LIBRARY_AVAILABLE:
            self.batch_match_button = QPushButton("🔍 批量自动匹配")
            self.batch_match_button.setStyleSheet("""
                QPushButton {
                    background-color: #ff9800;
                    color: white;
                    padding: 8px 16px;
                    font-weight: bold;
                    border: none;
                    border-radius: 4px;
                }
                QPushButton:hover {
                    background-color: #f57c00;
                }
            """)
            self.batch_match_button.setToolTip("对所有提示词进行批量智能匹配\n自动填充参考图")
            self.batch_match_button.clicked.connect(self.batch_auto_match)
            button_layout.addWidget(self.batch_match_button)
        
        # 查找和替换按钮（新增）
        self.find_replace_button = QPushButton("🔍 查找替换")
        self.find_replace_button.setToolTip("在首帧提示词列中查找和替换文本")
        self.find_replace_button.clicked.connect(self.show_find_replace_dialog)
        button_layout.addWidget(self.find_replace_button)
        
        # AI改写提示词按钮（新增 - 占位）
        self.ai_rewrite_button = QPushButton("🤖 AI改写")
        self.ai_rewrite_button.setStyleSheet("""
            QPushButton {
                background-color: #9c27b0;
                color: white;
                padding: 8px 16px;
                font-weight: bold;
                border: none;
                border-radius: 4px;
            }
            QPushButton:hover {
                background-color: #7b1fa2;
            }
            QPushButton:disabled {
                background-color: #cccccc;
                color: #666666;
            }
        """)
        self.ai_rewrite_button.setToolTip("使用AI改写选中的提示词（功能开发中）")
        self.ai_rewrite_button.clicked.connect(self.ai_rewrite_prompts)
        self.ai_rewrite_button.setEnabled(False)  # 功能开发中，暂时禁用
        button_layout.addWidget(self.ai_rewrite_button)
        
        # AI二次生成按钮（新增）
        self.ai_regenerate_button = QPushButton("🔄 AI重新生成")
        self.ai_regenerate_button.setStyleSheet("""
            QPushButton {
                background-color: #2196f3;
                color: white;
                padding: 8px 16px;
                font-weight: bold;
                border: none;
                border-radius: 4px;
            }
            QPushButton:hover {
                background-color: #1976d2;
            }
        """)
        self.ai_regenerate_button.setToolTip("对选中的行使用AI重新生成提示词")
        self.ai_regenerate_button.clicked.connect(self.ai_regenerate_selected)
        button_layout.addWidget(self.ai_regenerate_button)
        
        self.delete_prompt_button = QPushButton("🗑️ 删除选中")
        self.delete_prompt_button.clicked.connect(self.delete_selected_prompts)
        button_layout.addWidget(self.delete_prompt_button)
        
        self.clear_prompts_button = QPushButton("🗑️ 清空全部")
        self.clear_prompts_button.clicked.connect(self.clear_prompts)
        button_layout.addWidget(self.clear_prompts_button)
        
        # 导出提示词按钮
        self.export_prompts_button = QPushButton("📤 导出CSV")
        self.export_prompts_button.clicked.connect(self.export_prompts_to_csv)
        self.export_prompts_button.setToolTip("导出提示词文本到CSV文件（仅文字）")
        button_layout.addWidget(self.export_prompts_button)
        
        # 导出JSON按钮（包含图片）
        self.export_json_button = QPushButton("💾 导出JSON")
        self.export_json_button.clicked.connect(self.export_to_json)
        self.export_json_button.setToolTip("导出完整数据到JSON文件（包含文字和图片）")
        self.export_json_button.setStyleSheet("""
            QPushButton {
                background-color: #4caf50;
                color: white;
                border: none;
                padding: 5px 15px;
                border-radius: 4px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #45a049;
            }
        """)
        button_layout.addWidget(self.export_json_button)
        
        # 导入JSON按钮（包含图片）
        self.import_json_button = QPushButton("📂 导入JSON")
        self.import_json_button.clicked.connect(self.import_from_json)
        self.import_json_button.setToolTip("从JSON文件导入完整数据（包含文字和图片）")
        self.import_json_button.setStyleSheet("""
            QPushButton {
                background-color: #2196f3;
                color: white;
                border: none;
                padding: 5px 15px;
                border-radius: 4px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #1976d2;
            }
        """)
        button_layout.addWidget(self.import_json_button)
        
        button_layout.addStretch()
        
        # 风格选择
        style_layout = QHBoxLayout()
        style_label = QLabel("🎨 风格:")
        style_label.setStyleSheet("color: #666; font-weight: bold;")
        style_layout.addWidget(style_label)
        
        self.main_style_combo = QComboBox()
        self.main_style_combo.setMinimumWidth(200)
        self.main_style_combo.setStyleSheet("""
            QComboBox {
                padding: 5px;
                border: 1px solid #ccc;
                border-radius: 4px;
                background-color: white;
            }
            QComboBox:hover {
                border-color: #2196f3;
            }
            QComboBox::drop-down {
                border: none;
                padding-right: 10px;
            }
        """)
        self.main_style_combo.currentTextChanged.connect(self.on_main_style_changed)
        style_layout.addWidget(self.main_style_combo)
        
        # 将风格选择添加到button_layout
        style_widget = QWidget()
        style_widget.setLayout(style_layout)
        button_layout.addWidget(style_widget)
        
        # 使用提示
        usage_hint = QLabel("💡 双击提示词可编辑")
        usage_hint.setStyleSheet("color: #666; font-size: 12px; font-style: italic;")
        button_layout.addWidget(usage_hint)
        
        # 统计信息
        self.prompt_stats_label = QLabel("总计: 0 个提示词")
        self.prompt_stats_label.setStyleSheet("color: #666; font-size: 14px;")
        button_layout.addWidget(self.prompt_stats_label)
        
        layout.addLayout(button_layout)
        
        # 提示词表格（重构为6列）
        self.prompt_table = QTableWidget()
        self.prompt_table.setColumnCount(7)
        self.prompt_table.setHorizontalHeaderLabels([
            "组编号",       # 列0: G1, G2, G3...
            "原始图片",     # 列1: 视频首帧缩略图
            "首帧提示词",   # 列2: AI生成的提示词
            "视频提示词",   # 列3: 视频场景描述
            "参考图",       # 列4: 1-5张角色参考图
            "状态",         # 列5: Sora生图状态
            "生成图片"      # 列6: Sora生成的图片
        ])
        
        # 设置表格属性
        self.prompt_table.setAlternatingRowColors(False)  # 禁用斑马纹，全部白色背景
        self.prompt_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        # 禁用直接编辑（使用自定义对话框编辑）
        self.prompt_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        
        # 设置表格图标尺寸（重要：这决定了缩略图在表格中的显示大小）
        self.prompt_table.setIconSize(QSize(120, 90))  # 调整为更合适的缩略图大小
        
        # 设置列宽
        header = self.prompt_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)   # 组编号列固定
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)   # 原始图片列固定
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch) # 首帧提示词列自适应
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch) # 视频提示词列自适应
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)   # 参考图列固定
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.Fixed)   # 状态列固定
        header.setSectionResizeMode(6, QHeaderView.ResizeMode.Fixed)   # 生成图片列固定
        
        self.prompt_table.setColumnWidth(0, 80)    # 组编号列
        self.prompt_table.setColumnWidth(1, 140)   # 原始图片列（120px图片+边距）
        # 列2（首帧提示词）和列3（视频提示词）自适应
        self.prompt_table.setColumnWidth(4, 500)   # 参考图列（5张缩略图+按钮，从400改为500）
        self.prompt_table.setColumnWidth(5, 100)   # 状态列
        self.prompt_table.setColumnWidth(6, 140)   # 生成图片列
        
        # 设置行高自适应内容
        self.prompt_table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.prompt_table.verticalHeader().setMinimumSectionSize(200)  # 设置足够的行高以完整显示180px缩略图
        
        # 隐藏行号，避免与编号列混淆
        self.prompt_table.verticalHeader().setVisible(False)
        
        # 设置文本换行
        self.prompt_table.setWordWrap(True)
        
        # 设置自定义委托
        self.table_delegate = PromptTableDelegate()
        self.prompt_table.setItemDelegate(self.table_delegate)
        
        # 连接信号
        self.prompt_table.cellChanged.connect(self.on_table_cell_changed)
        self.prompt_table.cellDoubleClicked.connect(self.on_table_cell_double_clicked)
        
        layout.addWidget(self.prompt_table)
    
    def create_generation_card(self, parent_layout):
        """创建生成控制卡片"""
        generation_card = QGroupBox("🚀 生成控制")
        parent_layout.addWidget(generation_card)
        
        layout = QVBoxLayout(generation_card)
        
        # 生成按钮和进度信息
        control_layout = QHBoxLayout()
        
        # 智能生成按钮
        self.generate_button = QPushButton("🚀 智能生成(仅新增)")
        self.generate_button.setMinimumHeight(50)
        self.generate_button.setStyleSheet("""
            QPushButton {
                background-color: #4caf50;
                font-size: 16px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #45a049;
            }
        """)
        self.generate_button.clicked.connect(self.start_generation)
        control_layout.addWidget(self.generate_button)
        
        # 暂停生成按钮
        self.pause_generation_button = QPushButton("⏸️ 暂停生成")
        self.pause_generation_button.setMinimumHeight(50)
        self.pause_generation_button.setStyleSheet("""
            QPushButton {
                background-color: #ff9800;
                font-size: 14px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #f57c00;
            }
            QPushButton:disabled {
                background-color: #cccccc;
                color: #666666;
            }
        """)
        self.pause_generation_button.clicked.connect(self.pause_generation)
        self.pause_generation_button.setEnabled(False)  # 初始状态禁用
        control_layout.addWidget(self.pause_generation_button)
        
        # 恢复生成按钮
        self.resume_generation_button = QPushButton("▶️ 恢复生成")
        self.resume_generation_button.setMinimumHeight(50)
        self.resume_generation_button.setStyleSheet("""
            QPushButton {
                background-color: #2196f3;
                font-size: 14px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #1976d2;
            }
            QPushButton:disabled {
                background-color: #cccccc;
                color: #666666;
            }
        """)
        self.resume_generation_button.clicked.connect(self.resume_generation)
        self.resume_generation_button.setEnabled(False)  # 初始状态禁用
        control_layout.addWidget(self.resume_generation_button)
        
        # 重新生成选中按钮
        self.regenerate_selected_button = QPushButton("🔄 重新生成选中")
        self.regenerate_selected_button.setMinimumHeight(50)
        self.regenerate_selected_button.setStyleSheet("""
            QPushButton {
                background-color: #2196f3;
                font-size: 14px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #1976d2;
            }
        """)
        self.regenerate_selected_button.clicked.connect(self.start_regenerate_selected)
        control_layout.addWidget(self.regenerate_selected_button)
        
        # 重新生成全部按钮
        self.regenerate_all_button = QPushButton("🔄 重新生成全部")
        self.regenerate_all_button.setMinimumHeight(50)
        self.regenerate_all_button.setStyleSheet("""
            QPushButton {
                background-color: #ff9800;
                font-size: 14px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #f57c00;
            }
        """)
        self.regenerate_all_button.clicked.connect(self.start_regenerate_all)
        control_layout.addWidget(self.regenerate_all_button)
        
        # 进度信息
        progress_layout = QVBoxLayout()
        
        self.overall_progress_label = QLabel("等待开始...")
        self.overall_progress_label.setStyleSheet("font-size: 14px; font-weight: bold; color: #333;")
        progress_layout.addWidget(self.overall_progress_label)
        
        self.overall_progress_bar = QProgressBar()
        self.overall_progress_bar.setVisible(False)
        progress_layout.addWidget(self.overall_progress_bar)
        
        control_layout.addLayout(progress_layout)
        
        layout.addLayout(control_layout)
    
    def open_settings(self):
        """打开设置中心"""
        dialog = SettingsDialog(self)
        dialog.exec()
    
    def open_video_processor(self):
        """打开视频处理对话框"""
        if not VIDEO_PROCESSOR_AVAILABLE:
            QMessageBox.warning(
                self,
                "功能不可用",
                "视频处理功能需要安装额外的依赖包。\n\n"
                "请运行以下命令安装：\n"
                "pip install opencv-python google-generativeai pillow"
            )
            return
        
        try:
            dialog = VideoProcessDialog(self)
            # 连接信号，接收生成的提示词
            dialog.prompts_generated.connect(self.import_prompts_from_video)
            dialog.exec()
        except Exception as e:
            logging.error(f"打开视频处理对话框失败: {e}", exc_info=True)
            QMessageBox.critical(
                self,
                "错误",
                f"打开视频处理对话框失败：\n{str(e)}"
            )
    
    def open_character_manager(self):
        """打开角色库管理对话框"""
        if not CHARACTER_LIBRARY_AVAILABLE:
            QMessageBox.warning(
                self,
                "功能不可用",
                "角色库管理功能需要安装额外的依赖包。\n\n"
                "请确保 character_library.py 和 character_manager_dialog.py 文件存在"
            )
            return
        
        try:
            dialog = CharacterManagerDialog(self)
            dialog.exec()
        except Exception as e:
            logging.error(f"打开角色库管理对话框失败: {e}", exc_info=True)
            QMessageBox.critical(
                self,
                "错误",
                f"打开角色库管理对话框失败：\n{str(e)}"
            )
    
    def import_prompts_from_video(self, prompts_data):
        """从视频处理导入提示词
        
        Args:
            prompts_data: list of dict, 每个dict包含: number, prompt, status, image_url, error_msg
        """
        try:
            logging.info(f"开始导入视频提示词，共 {len(prompts_data) if prompts_data else 0} 条")
            
            if not prompts_data:
                logging.warning("prompts_data为空，取消导入")
                return
            
            # 清空现有提示词
            reply = QMessageBox.question(
                self,
                "导入提示词",
                f"即将导入 {len(prompts_data)} 条提示词。\n\n"
                "是否清空现有提示词？\n"
                "选择「是」将清空现有提示词\n"
                "选择「否」将追加到现有提示词后",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel
            )
            
            if reply == QMessageBox.StandardButton.Cancel:
                logging.info("用户取消导入")
                return
            
            if reply == QMessageBox.StandardButton.Yes:
                # 清空现有数据
                self.prompt_table_data.clear()
                self.prompt_numbers.clear()
                self.generated_images.clear()
                logging.info("已清空现有提示词")
            
            # 计算起始组号
            start_group_number = len(self.prompt_table_data) + 1
            
            # 导入新提示词（支持新的数据结构）
            for i, prompt_item in enumerate(prompts_data):
                try:
                    group_num = start_group_number + i
                    new_item = {
                        'group_number': prompt_item.get('group_number', f"G{group_num}"),  # 使用传入的组编号
                        'number': str(group_num),                   # 保留：向后兼容
                        'prompt': prompt_item.get('prompt', ''),
                        'status': '待处理',
                        'image_url': '',
                        'error_msg': '',
                        'original_image': prompt_item.get('original_image'),  # 新增：原始图片
                        'reference_images': prompt_item.get('reference_images', []),  # 新增：参考图
                        'extracted_characters': prompt_item.get('extracted_characters', []),  # 新增：提取的角色名
                        'first_frame_prompt': prompt_item.get('first_frame_prompt', ''),  # 新增：首帧提示词
                        'video_prompt_text': prompt_item.get('video_prompt_text', '')  # 新增：视频提示词
                    }
                    self.prompt_table_data.append(new_item)
                    self.prompt_numbers[new_item['prompt']] = str(group_num)
                    logging.info(f"导入组 {new_item['group_number']}: {len(new_item.get('reference_images', []))} 张参考图")
                except Exception as e:
                    logging.error(f"导入第 {i+1} 条提示词失败: {e}", exc_info=True)
                    continue
            
            # 刷新表格显示
            try:
                self.refresh_prompt_table()
            except Exception as e:
                logging.error(f"刷新提示词表格失败: {e}", exc_info=True)
                raise
            
            QMessageBox.information(
                self,
                "导入成功",
                f"成功导入 {len(prompts_data)} 条提示词！\n\n"
                "您现在可以开始批量生成图片。"
            )
            
            logging.info(f"从视频处理导入了 {len(prompts_data)} 条提示词")
            
        except Exception as e:
            logging.error(f"导入提示词失败: {e}", exc_info=True)
            QMessageBox.critical(
                self,
                "导入失败",
                f"导入提示词时出错：\n{str(e)}"
            )
    
    def refresh_ui_after_settings(self):
        """设置应用后刷新界面"""
        # 更新快捷状态显示
        save_status = "已设置" if self.save_path else "未设置"
        active_tasks = len(self.async_tasks) if hasattr(self, 'async_tasks') else 0
        max_tasks = self.max_concurrent_tasks if hasattr(self, 'max_concurrent_tasks') else self.thread_count
        self.quick_status_label.setText(f"API平台: {self.api_platform} | 并发任务: {active_tasks}/{max_tasks} | 保存路径: {save_status}")
        
        # 更新异步任务的最大并发数
        if hasattr(self, 'max_concurrent_tasks'):
            self.max_concurrent_tasks = self.thread_count
        
        # 刷新主界面的风格选择下拉框
        if hasattr(self, 'main_style_combo'):
            self.refresh_main_style_combo()
            
        # 如果当前密钥存在，自动应用密钥
        if self.current_key_name and self.current_key_name in self.key_library:
            key_data = self.key_library[self.current_key_name]
            self.api_key = key_data['api_key']
            self.api_platform = key_data['platform']
            # 更新最后使用时间
            key_data['last_used'] = time.strftime('%Y-%m-%d %H:%M:%S')
    
    def update_thread_status(self):
        """更新异步任务状态显示"""
        if hasattr(self, 'async_tasks') and hasattr(self, 'quick_status_label'):
            save_status = "已设置" if self.save_path else "未设置"
            active_tasks = len(self.async_tasks)
            max_tasks = self.max_concurrent_tasks
            self.quick_status_label.setText(f"API平台: {self.api_platform} | 并发任务: {active_tasks}/{max_tasks} | 保存路径: {save_status}")
    
    def run_async_worker(self, prompt, image_data_list, number, idx, original_prompt):
        """运行异步Worker"""
        logging.info(f"🔧 run_async_worker 开始执行")
        logging.info(f"  参数: prompt={prompt[:50]}..., number={number}, idx={idx}")
        logging.info(f"  图片数据列表长度: {len(image_data_list)}")
        
        try:
            # 在主线程中创建信号对象（关键！）
            logging.info(f"  在主线程中创建WorkerSignals...")
            signals = WorkerSignals()
            
            # 连接信号到槽函数
            signals.finished.connect(lambda p, url, num: self.handle_success(p, url, num, idx, original_prompt))
            signals.error.connect(lambda p, err: self.handle_error(p, err, idx, original_prompt))
            signals.progress.connect(lambda p, status: self.handle_progress(p, status, original_prompt))
            logging.info(f"  WorkerSignals在主线程中创建并连接成功")
            
            # 获取或创建事件循环
            logging.info(f"  调用 get_or_create_event_loop...")
            loop = self.get_or_create_event_loop()
            logging.info(f"  事件循环获取成功: {loop}")
            logging.info(f"  事件循环是否运行: {loop.is_running()}")
            logging.info(f"  事件循环是否关闭: {loop.is_closed()}")
            
            # 在事件循环中运行异步任务
            logging.info(f"  调用 asyncio.run_coroutine_threadsafe...")
            future = asyncio.run_coroutine_threadsafe(
                self._execute_async_worker(prompt, image_data_list, number, idx, original_prompt, signals),
                loop
            )
            logging.info(f"  asyncio.run_coroutine_threadsafe 调用成功")
            logging.info(f"  Future对象: {future}")
            logging.info(f"✅ 创建异步任务成功: {prompt[:50]}...")
        except Exception as e:
            logging.error(f"❌ 创建异步任务失败: {e}", exc_info=True)
            # 回退到错误处理
            self.handle_error(prompt, f"任务创建失败: {str(e)}", idx, original_prompt)
    
    def get_or_create_event_loop(self):
        """获取或创建事件循环"""
        logging.info(f"⚙️ get_or_create_event_loop 开始执行")
        
        # 检查是否已有事件循环
        has_loop = hasattr(self, '_event_loop')
        logging.info(f"  是否已有_event_loop属性: {has_loop}")
        
        if has_loop:
            is_closed = self._event_loop.is_closed()
            logging.info(f"  现有事件循环是否关闭: {is_closed}")
        else:
            is_closed = True
        
        if not has_loop or is_closed:
            logging.info(f"  需要创建新的事件循环")
            
            # 创建新的事件循环
            logging.info(f"  调用 asyncio.new_event_loop()...")
            self._event_loop = asyncio.new_event_loop()
            logging.info(f"  新事件循环创建成功: {self._event_loop}")
            
            # 在新线程中运行事件循环
            import threading
            logging.info(f"  准备创建后台线程运行事件循环...")
            
            def run_loop():
                logging.info(f"    🧵 后台线程启动 (Thread ID: {threading.get_ident()})")
                logging.info(f"    设置事件循环...")
                asyncio.set_event_loop(self._event_loop)
                logging.info(f"    启动事件循环 run_forever()...")
                try:
                    self._event_loop.run_forever()
                    logging.info(f"    事件循环已停止")
                except Exception as e:
                    logging.error(f"    ❌ 事件循环运行出错: {e}", exc_info=True)
            
            self._loop_thread = threading.Thread(target=run_loop, daemon=True)
            logging.info(f"  启动后台线程...")
            self._loop_thread.start()
            logging.info(f"  后台线程已启动")
            
            # 等待一小段时间确保线程启动
            import time
            time.sleep(0.1)
            logging.info(f"  后台线程状态: alive={self._loop_thread.is_alive()}")
        else:
            logging.info(f"  使用现有的事件循环")
        
        logging.info(f"✅ 返回事件循环: {self._event_loop}")
        return self._event_loop
    
    async def _execute_async_worker(self, prompt, image_data_list, number, idx, original_prompt, signals):
        """执行异步Worker"""
        logging.info(f"⚡ _execute_async_worker 开始执行 (async)")
        logging.info(f"  prompt={prompt[:50]}..., number={number}, idx={idx}")
        logging.info(f"  signals对象: {signals} (已在主线程中创建)")
        
        # 创建异步Worker
        logging.info(f"  创建AsyncWorker...")
        worker = AsyncWorker(prompt, self.api_key, image_data_list, self.api_platform, self.retry_count, number, signals, self.num_images)
        logging.info(f"  AsyncWorker创建成功（请求生成{self.num_images}张）")
        
        # 控制并发数量
        if not self.semaphore:
            logging.info(f"  创建Semaphore (并发数: {self.max_concurrent_tasks})...")
            self.semaphore = asyncio.Semaphore(self.max_concurrent_tasks)
            logging.info(f"  Semaphore创建成功")
        else:
            logging.info(f"  使用现有Semaphore")
        
        # 创建任务
        logging.info(f"  创建asyncio.Task...")
        task = asyncio.create_task(self._run_with_semaphore(worker))
        logging.info(f"  Task创建成功: {task}")
        
        self.async_tasks.add(task)
        logging.info(f"  Task已添加到async_tasks集合 (当前任务数: {len(self.async_tasks)})")
        
        # 任务完成后清理
        task.add_done_callback(self.async_tasks.discard)
        logging.info(f"  Task完成回调已设置")
        
        logging.info(f"  等待Task执行...")
        result = await task
        logging.info(f"✅ _execute_async_worker 执行完成")
        
        # 任务完成后，检查是否需要继续下一个任务
        if self.generation_in_progress and not self.generation_paused:
            # 使用QTimer在主线程中继续下一个任务
            QTimer.singleShot(100, self._continue_pending_generation)
        
        return result
    
    async def _run_with_semaphore(self, worker):
        """在信号量控制下运行Worker"""
        async with self.semaphore:
            await worker.run()
    
    def import_csv(self):
        """导入CSV文件"""
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "选择CSV文件",
            "",
            "CSV Files (*.csv)"
        )
        
        if file_path:
            try:
                # 尝试不同的编码方式读取CSV文件
                encodings = ['utf-8', 'gbk', 'gb2312', 'gb18030']
                df = None
                
                for encoding in encodings:
                    try:
                        df = pd.read_csv(file_path, encoding=encoding)
                        break
                    except UnicodeDecodeError:
                        continue
                
                if df is None:
                    QMessageBox.critical(self, "错误", "无法读取CSV文件，请确保文件编码为UTF-8、GBK、GB2312或GB18030")
                    return
                
                # 检查是否存在"分镜提示词"列
                if "分镜提示词" not in df.columns:
                    QMessageBox.critical(self, "错误", "CSV文件中没有找到'分镜提示词'列")
                    return
                
                # 检查是否存在"分镜编号"列
                has_number_column = "分镜编号" in df.columns
                
                # 清空现有数据
                self.prompt_table_data.clear()
                self.prompt_numbers.clear()
                
                # 添加提示词到数据
                for index, row in df.iterrows():
                    prompt = row["分镜提示词"]
                    if pd.notna(prompt):
                        prompt_str = str(prompt)
                        
                        # 确定编号
                        if has_number_column:
                            number = row["分镜编号"]
                            if pd.notna(number):
                                display_number = str(number)
                            else:
                                display_number = str(index + 1)
                        else:
                            display_number = str(index + 1)
                        
                        # 添加到数据列表
                        self.prompt_table_data.append({
                            'number': display_number,
                            'prompt': prompt_str,
                            'status': '等待中',
                            'image_url': '',
                            'error_msg': ''
                        })
                        
                        self.prompt_numbers[prompt_str] = display_number
                
                # 刷新表格显示
                self.refresh_prompt_table()
                self.update_prompt_stats()
                QMessageBox.information(self, "成功", f"成功导入 {len(self.prompt_table_data)} 个提示词")
                
            except Exception as e:
                QMessageBox.critical(self, "错误", f"导入CSV文件失败: {str(e)}")
    
    def import_txt_file(self):
        """导入TXT文件（支持CSV格式和纯文本格式）"""
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "选择TXT文件",
            "",
            "Text Files (*.txt);;All Files (*)"
        )
        
        if file_path:
            try:
                # 尝试不同的编码方式读取TXT文件
                encodings = ['utf-8', 'gbk', 'gb2312', 'gb18030']
                content = None
                
                for encoding in encodings:
                    try:
                        with open(file_path, 'r', encoding=encoding) as f:
                            content = f.read()
                        break
                    except UnicodeDecodeError:
                        continue
                
                if content is None:
                    QMessageBox.critical(self, "错误", "无法读取TXT文件，请确保文件编码为UTF-8、GBK、GB2312或GB18030")
                    return
                
                # 检查文件格式并解析
                file_ext = file_path.lower().split('.')[-1]
                
                if file_ext == 'txt' and '组编号' in content and '首帧提示词' in content:
                    # 解析特殊格式的TXT文件（多行提示词）
                    try:
                        # 处理不同的换行符格式
                        content = content.replace('\r\n', '\n').replace('\r', '\n')
                        lines = content.split('\n')
                        
                        logging.info(f"特殊格式TXT文件解析开始，总行数: {len(lines)}")
                        
                        prompts = []
                        current_prompt = None
                        current_video_prompt = None
                        in_first_prompt = False
                        in_video_prompt = False
                        prompt_count = 0
                        
                        for i, line in enumerate(lines):
                            line = line.strip()
                            
                            # 跳过标题行
                            if i == 0 and '组编号' in line:
                                continue
                            
                            # 检测新的提示词开始（数字开头）
                            if line and line[0].isdigit() and ',' in line:
                                # 保存上一个提示词
                                if current_prompt:
                                    prompts.append({
                                        'first_prompt': current_prompt.strip(),
                                        'video_prompt': current_video_prompt.strip() if current_video_prompt else ''
                                    })
                                    prompt_count += 1
                                    logging.debug(f"第{prompt_count}个提示词: {current_prompt[:50]}...")
                                
                                # 开始新的提示词
                                parts = line.split(',', 3)  # 最多分割3次
                                if len(parts) >= 2:
                                    current_prompt = parts[1].strip('"')
                                    current_video_prompt = ''
                                    in_first_prompt = True
                                    in_video_prompt = False
                                    
                                    # 如果首帧提示词在同一行开始
                                    if current_prompt.startswith('['):
                                        in_first_prompt = True
                                    else:
                                        current_prompt = ''
                                continue
                            
                            # 处理首帧提示词内容
                            if in_first_prompt and not in_video_prompt:
                                if line.startswith('","') and line.endswith('","'):
                                    # 首帧提示词结束，视频提示词开始
                                    prompt_end = line[3:-3]  # 去掉 '","' 和 '","'
                                    if current_prompt:
                                        current_prompt += '\n' + prompt_end
                                    else:
                                        current_prompt = prompt_end
                                    in_first_prompt = False
                                    in_video_prompt = True
                                    current_video_prompt = ''
                                elif line.startswith('","'):
                                    # 首帧提示词结束
                                    prompt_end = line[3:]  # 去掉 '","'
                                    if current_prompt:
                                        current_prompt += '\n' + prompt_end
                                    else:
                                        current_prompt = prompt_end
                                    in_first_prompt = False
                                    in_video_prompt = True
                                    current_video_prompt = ''
                                elif line.endswith('","'):
                                    # 首帧提示词结束
                                    prompt_end = line[:-3]  # 去掉 '","'
                                    if current_prompt:
                                        current_prompt += '\n' + prompt_end
                                    else:
                                        current_prompt = prompt_end
                                    in_first_prompt = False
                                    in_video_prompt = True
                                    current_video_prompt = ''
                                else:
                                    # 继续首帧提示词
                                    if current_prompt:
                                        current_prompt += '\n' + line
                                    else:
                                        current_prompt = line
                                continue
                            
                            # 处理视频提示词内容
                            if in_video_prompt:
                                if line.endswith('"') and not line.startswith('"'):
                                    # 视频提示词结束
                                    if current_video_prompt:
                                        current_video_prompt += '\n' + line[:-1]  # 去掉最后的引号
                                    else:
                                        current_video_prompt = line[:-1]
                                    in_video_prompt = False
                                else:
                                    # 继续视频提示词
                                    if current_video_prompt:
                                        current_video_prompt += '\n' + line
                                    else:
                                        current_video_prompt = line
                                continue
                        
                        # 保存最后一个提示词
                        if current_prompt:
                            prompts.append({
                                'first_prompt': current_prompt.strip(),
                                'video_prompt': current_video_prompt.strip() if current_video_prompt else ''
                            })
                            prompt_count += 1
                            logging.debug(f"第{prompt_count}个提示词: {current_prompt[:50]}...")
                        
                        # 处理文件末尾没有引号结尾的情况
                        if in_video_prompt and current_video_prompt:
                            # 如果还在视频提示词状态，说明文件没有以引号结尾
                            # 将当前视频提示词保存
                            if current_prompt:
                                # 更新最后一个提示词的视频提示词
                                if prompts:
                                    prompts[-1]['video_prompt'] = current_video_prompt.strip()
                                    logging.debug(f"更新最后一个提示词的视频提示词: {current_video_prompt[:50]}...")
                        
                        logging.info(f"特殊格式TXT解析完成，有效提示词数量: {len(prompts)}")
                        
                    except Exception as e:
                        logging.error(f"解析特殊格式TXT文件失败: {str(e)}", exc_info=True)
                        QMessageBox.critical(self, "错误", f"解析特殊格式TXT文件失败: {str(e)}")
                        return
                else:
                    # 解析纯文本格式
                    content = content.replace('\r\n', '\n').replace('\r', '\n')
                    lines = content.split('\n')
                    prompts = []
                    
                    logging.info(f"纯文本TXT文件解析开始，总行数: {len(lines)}")
                    
                    for i, line in enumerate(lines):
                        line = line.strip()
                        if line:  # 跳过空行
                            prompts.append({
                                'first_prompt': line,
                                'video_prompt': ''
                            })
                            logging.debug(f"第{i+1}行有效内容: {line[:50]}...")
                        else:
                            logging.debug(f"第{i+1}行为空行，跳过")
                    
                    logging.info(f"纯文本TXT解析完成，有效提示词数量: {len(prompts)}")
                
                if not prompts:
                    QMessageBox.warning(self, "提示", "TXT文件中没有找到有效的提示词内容")
                    return
                
                # 清空现有数据
                self.prompt_table_data.clear()
                self.prompt_numbers.clear()
                
                # 添加提示词到数据
                for index, prompt_data in enumerate(prompts):
                    display_number = str(index + 1)
                    
                    # 添加到数据列表
                    self.prompt_table_data.append({
                        'number': display_number,
                        'prompt': prompt_data['first_prompt'],
                        'status': '等待中',
                        'image_url': '',
                        'error_msg': '',
                        'video_prompt': prompt_data['video_prompt'],
                        'original_image': None,
                        'reference_images': [],
                        'group_number': f"T{index + 1}"  # TXT导入的组编号
                    })
                    
                    self.prompt_numbers[prompt_data['first_prompt']] = display_number
                
                # 刷新表格显示
                self.refresh_prompt_table()
                self.update_prompt_stats()
                
                # 显示详细的导入信息
                QMessageBox.information(
                    self, 
                    "导入成功", 
                    f"成功导入 {len(self.prompt_table_data)} 个提示词\n\n"
                    f"首帧提示词: {len(self.prompt_table_data)} 个\n"
                    f"视频提示词: {sum(1 for p in self.prompt_table_data if p['video_prompt']) if self.prompt_table_data else 0} 个"
                )
                
            except Exception as e:
                QMessageBox.critical(self, "错误", f"导入TXT文件失败: {str(e)}")
    
    def clear_prompts(self):
        """清空导入的提示词列表"""
        if not self.prompt_table_data:
            QMessageBox.warning(self, "提示", "当前没有提示词可以清空")
            return
        
        reply = QMessageBox.question(
            self,
            "确认清空",
            f"确定要清空所有 {len(self.prompt_table_data)} 个提示词吗？\n此操作不可撤销。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        
        if reply == QMessageBox.StandardButton.Yes:
            self.prompt_table_data.clear()
            self.prompt_numbers.clear()
            self.refresh_prompt_table()
            self.update_prompt_stats()
            QMessageBox.information(self, "完成", "已清空所有提示词")
    
    def export_prompts_to_csv(self):
        """导出提示词到CSV文件"""
        if not self.prompt_table_data:
            QMessageBox.warning(self, "提示", "没有可导出的提示词数据")
            return
        
        # 选择保存路径
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "导出提示词",
            f"sora_prompts_{time.strftime('%Y%m%d_%H%M%S')}.csv",
            "CSV Files (*.csv);;All Files (*)"
        )
        
        if file_path:
            try:
                import pandas as pd
                
                # 准备导出数据
                export_data = []
                for data in self.prompt_table_data:
                    export_data.append({
                        '编号': data['number'],
                        '提示词': data['prompt'],
                        '状态': data['status'],
                        '错误信息': data.get('error_msg', ''),
                        '图片URL': data.get('image_url', '')
                    })
                
                # 创建DataFrame并导出
                df = pd.DataFrame(export_data)
                df.to_csv(file_path, index=False, encoding='utf-8-sig')
                
                QMessageBox.information(self, "导出成功", 
                    f"已成功导出 {len(export_data)} 个提示词到:\n{file_path}")
                
            except ImportError:
                QMessageBox.critical(self, "导出失败", "缺少pandas模块，无法导出CSV文件")
            except Exception as e:
                QMessageBox.critical(self, "导出失败", f"导出过程中出现错误: {str(e)}")
    
    def export_to_json(self):
        """导出完整数据到JSON文件（包含文字和图片）"""
        if not self.prompt_table_data:
            QMessageBox.warning(self, "提示", "没有可导出的数据")
            return
        
        # 选择保存路径
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "导出为JSON",
            f"sora_data_{time.strftime('%Y%m%d_%H%M%S')}.json",
            "JSON Files (*.json);;All Files (*)"
        )
        
        if not file_path:
            return
        
        try:
            # 准备导出数据
            export_data = {
                'version': '3.4',
                'export_time': time.strftime('%Y-%m-%d %H:%M:%S'),
                'total_count': len(self.prompt_table_data),
                'data': []
            }
            
            # 处理每一行数据
            for i, data in enumerate(self.prompt_table_data):
                try:
                    item = {
                        'group_number': data.get('group_number', f"G{i+1}"),
                        'number': data.get('number', str(i+1)),
                        'prompt': data.get('prompt', ''),
                        'video_prompt': data.get('video_prompt', ''),
                        'status': data.get('status', '等待中'),
                        'image_url': data.get('image_url', ''),
                        'error_msg': data.get('error_msg', '')
                    }
                    
                    # 处理原始图片（转base64或保存路径）
                    original_image = data.get('original_image')
                    if original_image:
                        if os.path.exists(original_image):
                            try:
                                with open(original_image, 'rb') as f:
                                    image_data = f.read()
                                    item['original_image'] = {
                                        'type': 'base64',
                                        'data': base64.b64encode(image_data).decode('utf-8'),
                                        'filename': os.path.basename(original_image)
                                    }
                                logging.info(f"原始图片已编码为base64: {original_image}")
                            except Exception as e:
                                logging.error(f"读取原始图片失败: {e}")
                                item['original_image'] = {
                                    'type': 'path',
                                    'data': original_image
                                }
                        else:
                            item['original_image'] = {
                                'type': 'path',
                                'data': original_image
                            }
                    else:
                        item['original_image'] = None
                    
                    # 处理参考图（转base64或保存路径）
                    reference_images = data.get('reference_images', [])
                    item['reference_images'] = []
                    for ref_img in reference_images:
                        if os.path.exists(ref_img):
                            try:
                                with open(ref_img, 'rb') as f:
                                    image_data = f.read()
                                    item['reference_images'].append({
                                        'type': 'base64',
                                        'data': base64.b64encode(image_data).decode('utf-8'),
                                        'filename': os.path.basename(ref_img)
                                    })
                                logging.info(f"参考图已编码为base64: {ref_img}")
                            except Exception as e:
                                logging.error(f"读取参考图失败: {e}")
                                item['reference_images'].append({
                                    'type': 'path',
                                    'data': ref_img
                                })
                        else:
                            item['reference_images'].append({
                                'type': 'path',
                                'data': ref_img
                            })
                    
                    # 添加其他字段
                    item['extracted_characters'] = data.get('extracted_characters', [])
                    
                    export_data['data'].append(item)
                    
                except Exception as e:
                    logging.error(f"导出第 {i+1} 行数据失败: {e}", exc_info=True)
                    continue
            
            # 保存到JSON文件
            with open(file_path, 'w', encoding='utf-8') as f:
                json.dump(export_data, f, ensure_ascii=False, indent=2)
            
            QMessageBox.information(
                self, "导出成功",
                f"✅ 成功导出 {len(export_data['data'])} 行数据！\n\n"
                f"导出信息：\n"
                f"• 文件路径：{file_path}\n"
                f"• 数据版本：{export_data['version']}\n"
                f"• 导出时间：{export_data['export_time']}\n\n"
                f"💡 图片已编码为base64，可以完整恢复"
            )
            
            logging.info(f"成功导出 {len(export_data['data'])} 行数据到: {file_path}")
            
        except Exception as e:
            logging.error(f"导出JSON失败: {e}", exc_info=True)
            QMessageBox.critical(self, "导出失败", f"导出过程中出现错误：\n{str(e)}")
    
    def import_from_json(self):
        """从JSON文件导入完整数据（包含文字和图片）"""
        # 选择文件
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "选择JSON文件",
            "",
            "JSON Files (*.json);;All Files (*)"
        )
        
        if not file_path:
            return
        
        try:
            # 读取JSON文件
            with open(file_path, 'r', encoding='utf-8') as f:
                import_data = json.load(f)
            
            # 验证数据格式
            if 'data' not in import_data:
                QMessageBox.critical(self, "导入失败", "JSON文件格式不正确：缺少'data'字段")
                return
            
            data_list = import_data['data']
            if not data_list:
                QMessageBox.warning(self, "提示", "JSON文件中没有数据")
                return
            
            # 询问是否清空现有数据
            reply = QMessageBox.question(
                self,
                "导入数据",
                f"即将导入 {len(data_list)} 行数据。\n\n"
                f"导入信息：\n"
                f"• 版本：{import_data.get('version', '未知')}\n"
                f"• 导出时间：{import_data.get('export_time', '未知')}\n\n"
                "是否清空现有数据？\n"
                "选择「是」将清空现有数据\n"
                "选择「否」将追加到现有数据后",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel
            )
            
            if reply == QMessageBox.StandardButton.Cancel:
                return
            
            if reply == QMessageBox.StandardButton.Yes:
                # 清空现有数据
                self.prompt_table_data.clear()
                self.prompt_numbers.clear()
                self.generated_images.clear()
                logging.info("已清空现有数据")
            
            # 计算起始组号
            start_index = len(self.prompt_table_data)
            
            # 导入数据
            success_count = 0
            error_count = 0
            
            for i, item in enumerate(data_list):
                try:
                    # 准备目标目录
                    if not os.path.exists('original_frames'):
                        os.makedirs('original_frames')
                    if not os.path.exists('reference_images'):
                        os.makedirs('reference_images')
                    
                    # 构建新数据项（保留图片列结构）
                    new_item = {
                        'group_number': item.get('group_number', f"G{start_index + i + 1}"),
                        'number': str(start_index + i + 1),
                        'prompt': item.get('prompt', ''),
                        'video_prompt': item.get('video_prompt', ''),
                        'status': '等待中',  # 重置状态
                        'image_url': '',     # 清空生成的图片
                        'error_msg': '',
                        'reference_images': [],
                        'extracted_characters': item.get('extracted_characters', [])
                    }
                    
                    # 恢复原始图片
                    original_image_data = item.get('original_image')
                    if original_image_data:
                        if isinstance(original_image_data, dict):
                            if original_image_data.get('type') == 'base64':
                                # 从base64恢复图片
                                try:
                                    image_bytes = base64.b64decode(original_image_data['data'])
                                    filename = original_image_data.get('filename', f'original_{start_index + i + 1}.png')
                                    save_path = os.path.join('original_frames', filename)
                                    
                                    with open(save_path, 'wb') as f:
                                        f.write(image_bytes)
                                    
                                    new_item['original_image'] = save_path
                                    logging.info(f"恢复原始图片: {save_path}")
                                except Exception as e:
                                    logging.error(f"恢复原始图片失败: {e}")
                                    new_item['original_image'] = None
                            elif original_image_data.get('type') == 'path':
                                # 使用路径（如果文件存在）
                                path = original_image_data['data']
                                if os.path.exists(path):
                                    new_item['original_image'] = path
                                else:
                                    new_item['original_image'] = None
                        elif isinstance(original_image_data, str):
                            # 兼容旧格式（直接是路径）
                            if os.path.exists(original_image_data):
                                new_item['original_image'] = original_image_data
                            else:
                                new_item['original_image'] = None
                    else:
                        new_item['original_image'] = None
                    
                    # 恢复参考图
                    reference_images_data = item.get('reference_images', [])
                    for j, ref_img_data in enumerate(reference_images_data):
                        if isinstance(ref_img_data, dict):
                            if ref_img_data.get('type') == 'base64':
                                # 从base64恢复参考图
                                try:
                                    image_bytes = base64.b64decode(ref_img_data['data'])
                                    filename = ref_img_data.get('filename', f'ref_{start_index + i + 1}_{j + 1}.png')
                                    save_path = os.path.join('reference_images', filename)
                                    
                                    with open(save_path, 'wb') as f:
                                        f.write(image_bytes)
                                    
                                    new_item['reference_images'].append(save_path)
                                    logging.info(f"恢复参考图: {save_path}")
                                except Exception as e:
                                    logging.error(f"恢复参考图失败: {e}")
                            elif ref_img_data.get('type') == 'path':
                                # 使用路径（如果文件存在）
                                path = ref_img_data['data']
                                if os.path.exists(path):
                                    new_item['reference_images'].append(path)
                        elif isinstance(ref_img_data, str):
                            # 兼容旧格式（直接是路径）
                            if os.path.exists(ref_img_data):
                                new_item['reference_images'].append(ref_img_data)
                    
                    # 添加到数据列表
                    self.prompt_table_data.append(new_item)
                    self.prompt_numbers[new_item['prompt']] = new_item['number']
                    success_count += 1
                    
                except Exception as e:
                    logging.error(f"导入第 {i+1} 行数据失败: {e}", exc_info=True)
                    error_count += 1
                    continue
            
            # 刷新表格显示
            self.refresh_prompt_table()
            self.update_prompt_stats()
            
            # 显示导入结果
            result_msg = f"✅ 导入完成！\n\n"
            result_msg += f"📊 导入统计：\n"
            result_msg += f"• 成功：{success_count} 行\n"
            if error_count > 0:
                result_msg += f"• 失败：{error_count} 行\n"
            result_msg += f"• 总计：{len(data_list)} 行\n\n"
            result_msg += f"💡 图片列已完整恢复"
            
            QMessageBox.information(self, "导入成功", result_msg)
            
            logging.info(f"成功导入 {success_count} 行数据，失败 {error_count} 行")
            
        except json.JSONDecodeError as e:
            QMessageBox.critical(self, "导入失败", f"JSON文件格式错误：\n{str(e)}")
        except Exception as e:
            logging.error(f"导入JSON失败: {e}", exc_info=True)
            QMessageBox.critical(self, "导入失败", f"导入过程中出现错误：\n{str(e)}")
    
    def refresh_main_style_combo(self):
        """刷新主界面的风格选择下拉框"""
        # 阻止信号触发，避免循环调用
        self.main_style_combo.blockSignals(True)
        
        current_text = self.main_style_combo.currentText()
        
        self.main_style_combo.clear()
        self.main_style_combo.addItem("选择风格...")
        
        for style_name in self.style_library.keys():
            self.main_style_combo.addItem(style_name)
        
        # 优先使用当前配置的风格，然后是之前的选择
        target_style = None
        if self.current_style and self.current_style in self.style_library:
            target_style = self.current_style
        elif current_text and current_text != "选择风格..." and current_text in self.style_library:
            target_style = current_text
        
        if target_style:
            self.main_style_combo.setCurrentText(target_style)
        else:
            self.main_style_combo.setCurrentIndex(0)  # 选择"选择风格..."
        
        # 恢复信号
        self.main_style_combo.blockSignals(False)
    
    def on_main_style_changed(self, style_name):
        """主界面风格选择变化处理"""
        if style_name == "选择风格..." or style_name == "":
            self.current_style = ""
            self.custom_style_content = ""
        else:
            if style_name in self.style_library:
                self.current_style = style_name
                self.custom_style_content = self.style_library[style_name]['content']
                
                # 更新使用次数
                self.style_library[style_name]['usage_count'] = self.style_library[style_name].get('usage_count', 0) + 1
        
        # 保存配置
        self.save_config()
    
    def update_prompt_stats(self):
        """更新提示词统计"""
        count = len(self.prompt_table_data)
        self.prompt_stats_label.setText(f"总计: {count} 个提示词")
    

    def refresh_prompt_table(self):
        """刷新提示词表格显示（支持新的6列结构）"""
        try:
            # 检查表格是否初始化
            if not hasattr(self, 'prompt_table') or self.prompt_table is None:
                logging.error("prompt_table 未初始化")
                return
            
            if not hasattr(self, 'prompt_table_data'):
                logging.error("prompt_table_data 未初始化")
                return
            
            self.prompt_table.setRowCount(len(self.prompt_table_data))
        except Exception as e:
            logging.error(f"设置表格行数失败: {e}", exc_info=True)
            return
        
        for row, data in enumerate(self.prompt_table_data):
            try:
                self._refresh_single_row(row, data)
            except Exception as e:
                logging.error(f"刷新行 {row} 失败: {e}", exc_info=True)
                # 继续处理下一行，不要让一行的错误影响整个表格
                continue
    
    def _refresh_single_row(self, row, data):
        """刷新单个表格行（从refresh_prompt_table中提取，便于异常隔离）"""
        # 确保数据结构完整（向后兼容）
        if 'group_number' not in data:
            data['group_number'] = f"G{row + 1}"
        if 'original_image' not in data:
            data['original_image'] = None
        if 'reference_images' not in data:
            data['reference_images'] = []
        
        # 列0: 组编号
        group_number_item = QTableWidgetItem(data['group_number'])
        group_number_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        self.prompt_table.setItem(row, 0, group_number_item)
        
        # 列1: 原始图片（视频首帧）
        if THUMBNAIL_WIDGETS_AVAILABLE and data.get('original_image'):
            # 使用缩略图组件显示实际图片
            thumbnail = ThumbnailLabel(data['original_image'], size=(120, 90))
            thumbnail.clicked.connect(lambda checked=False, r=row: self.manage_original_image(r))
            
            # 创建容器居中显示
            container = QWidget()
            layout = QHBoxLayout(container)
            layout.setContentsMargins(5, 5, 5, 5)
            layout.addWidget(thumbnail)
            layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
            
            self.prompt_table.setCellWidget(row, 1, container)
        elif not data.get('original_image'):
            # 没有图片时，显示上传按钮
            container = QWidget()
            layout = QVBoxLayout(container)
            layout.setContentsMargins(5, 5, 5, 5)
            layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
            
            upload_btn = QPushButton("📤\n上传图片")
            upload_btn.setFixedSize(120, 90)
            upload_btn.setStyleSheet("""
                QPushButton {
                    background-color: #f0f0f0;
                    border: 2px dashed #ccc;
                    border-radius: 4px;
                    color: #666;
                    font-size: 11px;
                }
                QPushButton:hover {
                    background-color: #e3f2fd;
                    border-color: #1976d2;
                    color: #1976d2;
                }
            """)
            upload_btn.setToolTip("点击上传原始图片")
            upload_btn.clicked.connect(lambda checked=False, r=row: self.upload_original_image(r))
            layout.addWidget(upload_btn)
            
            self.prompt_table.setCellWidget(row, 1, container)
        else:
            # 降级显示：使用文本
            original_img_item = QTableWidgetItem()
            original_img_item.setFlags(original_img_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            original_img_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if data.get('original_image'):
                original_img_item.setText("[首帧]")
                original_img_item.setToolTip("视频首帧图片\n双击管理")
            else:
                original_img_item.setText("[上传]")
                original_img_item.setForeground(QColor("#1976d2"))
                original_img_item.setToolTip("双击上传原始图片")
            self.prompt_table.setItem(row, 1, original_img_item)
        
        # 列2: 首帧提示词
        prompt_item = QTableWidgetItem(data['prompt'])
        prompt_item.setToolTip("双击此处编辑提示词")
        prompt_item.setFlags(prompt_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        prompt_item.setTextAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.prompt_table.setItem(row, 2, prompt_item)
        
        # 列3: 视频提示词（新增）- 可编辑文本框
        video_prompt = data.get('video_prompt', '')
        video_prompt_item = QTableWidgetItem(video_prompt)
        video_prompt_item.setToolTip("双击此处编辑视频提示词")
        # 设置为可编辑
        video_prompt_item.setFlags(video_prompt_item.flags() | Qt.ItemFlag.ItemIsEditable)
        video_prompt_item.setTextAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.prompt_table.setItem(row, 3, video_prompt_item)
        
        # 列4: 参考图（1-5张）
        ref_images = data.get('reference_images', [])
        ref_count = len(ref_images)
        
        # 创建参考图容器（总是使用Widget，包含缩略图和按钮）
        ref_container = QWidget()
        ref_layout = QHBoxLayout(ref_container)
        ref_layout.setContentsMargins(5, 5, 5, 5)
        ref_layout.setSpacing(5)
        
        if THUMBNAIL_WIDGETS_AVAILABLE and ref_count > 0:
            # 显示最多5张缩略图
            for i, img_path in enumerate(ref_images[:5]):
                thumbnail = ThumbnailLabel(img_path, size=(80, 80))
                thumbnail.clicked.connect(lambda checked=False, r=row: self.manage_reference_images(r))
                ref_layout.addWidget(thumbnail)
        
        # 智能匹配按钮（总是显示）
        if SMART_MATCHER_AVAILABLE and CHARACTER_LIBRARY_AVAILABLE:
            match_btn = QPushButton("🔍\n自动匹配")
            match_btn.setFixedSize(80, 80)
            match_btn.setStyleSheet("""
                QPushButton {
                    background-color: #fff3e0;
                    border: 2px solid #ff9800;
                    border-radius: 4px;
                    color: #ff9800;
                    font-size: 11px;
                    font-weight: bold;
                }
                QPushButton:hover {
                    background-color: #ffe0b2;
                    border-color: #f57c00;
                    color: #f57c00;
                }
            """)
            match_btn.setToolTip("智能匹配角色参考图\n自动从角色库搜索匹配")
            match_btn.clicked.connect(lambda checked=False, r=row: self.auto_match_characters(r))
            ref_layout.addWidget(match_btn)
        
        # 手动添加按钮（如果未满5张）
        if ref_count < 5:
            add_more_btn = QPushButton("+\n添加")
            add_more_btn.setFixedSize(80, 80)
            add_more_btn.setStyleSheet("""
                QPushButton {
                    background-color: #e3f2fd;
                    border: 2px dashed #1976d2;
                    border-radius: 4px;
                    color: #1976d2;
                    font-size: 12px;
                    font-weight: bold;
                }
                QPushButton:hover {
                    background-color: #bbdefb;
                }
            """)
            add_more_btn.clicked.connect(lambda checked=False, r=row: self.manage_reference_images(r))
            ref_layout.addWidget(add_more_btn)
        
        ref_layout.addStretch()
        self.prompt_table.setCellWidget(row, 4, ref_container)
        
        # 调整行高以适应内容
        self.prompt_table.resizeRowToContents(row)
        
        # 列5: 状态
        status_item = QTableWidgetItem(data['status'])
        status_item.setFlags(status_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.update_status_style(status_item, data['status'])
        self.prompt_table.setItem(row, 5, status_item)
        
        # 列6: 生成图片
        image_item = QTableWidgetItem()
        image_item.setFlags(image_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        image_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        self.prompt_table.setItem(row, 6, image_item)
        # 在设置表格项后再更新图片显示，避免覆盖
        self.update_image_display(row, data)
    
    def update_status_style(self, item, status):
        """更新状态列样式"""
        if status == "等待中":
            item.setBackground(QColor("#f0f0f0"))
            item.setForeground(QColor("#666"))
        elif status == "生成中":
            item.setBackground(QColor("#e3f2fd"))
            item.setForeground(QColor("#1976d2"))
        elif status == "成功":
            item.setBackground(QColor("#e8f5e8"))
            item.setForeground(QColor("#388e3c"))
        elif status == "失败":
            item.setBackground(QColor("#ffebee"))
            item.setForeground(QColor("#d32f2f"))
    
    def update_image_display(self, row, data):
        """更新图片显示"""
        if data['status'] == '成功':
            # 加载缩略图（使用ThumbnailLabel，支持hover）
            self.load_and_set_thumbnail(row, data['number'])
        elif data['status'] == '下载中':
            # 显示下载中状态
            text_label = QLabel("📥 下载中...")
            text_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            text_label.setStyleSheet("color: #1976d2; font-weight: bold;")
            text_label.setToolTip("图片正在下载中，请稍候...")
            self.prompt_table.setCellWidget(row, 6, text_label)
        elif data['status'] == '失败':
            # 显示详细的失败信息
            error_msg = data.get('error_msg', '生成失败')
            # 简化错误信息，保留关键部分
            if len(error_msg) > 100:
                error_msg = error_msg[:100] + "..."
            
            text_label = QLabel(f"❌ 失败:\n{error_msg}")
            text_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            text_label.setStyleSheet("color: #d32f2f;")
            text_label.setToolTip(data.get('error_msg', '生成失败'))
            text_label.setWordWrap(True)
            self.prompt_table.setCellWidget(row, 6, text_label)
        else:
            # 其他状态（等待中、生成中等）- 清空单元格
            self.prompt_table.setCellWidget(row, 6, None)
            # 确保item存在
            item = self.prompt_table.item(row, 6)
            if item:
                item.setText("")
                item.setIcon(QIcon())
                item.setToolTip("")
    
    def load_and_set_thumbnail(self, row, image_number):
        """从本地文件加载并设置缩略图（使用ThumbnailLabel支持hover预览）"""
        try:
            # 检查保存路径是否设置
            if not self.save_path:
                # 显示文本提示
                text_label = QLabel("路径未设置")
                text_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
                text_label.setStyleSheet("color: #ff9800;")
                text_label.setToolTip("请先在设置中心配置保存路径")
                self.prompt_table.setCellWidget(row, 6, text_label)
                return
            
            # 获取实际文件名（支持多张图片）
            data = self.prompt_table_data[row] if row < len(self.prompt_table_data) else None
            actual_filenames = data.get('actual_filenames', [data.get('actual_filename')]) if data else []
            
            # 过滤None值
            actual_filenames = [f for f in actual_filenames if f]
            
            if not actual_filenames:
                # 使用基础文件名（向后兼容）
                actual_filenames = [f"{image_number}.png"]
            
            # 使用第一张图片作为显示
            filename = actual_filenames[0]
            file_path = os.path.join(self.save_path, filename)
            
            # 检查文件是否存在
            if not os.path.exists(file_path):
                # 显示文本提示
                text_label = QLabel("文件未找到")
                text_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
                text_label.setStyleSheet("color: #ff9800;")
                text_label.setToolTip(f"本地图片文件不存在: {filename}")
                self.prompt_table.setCellWidget(row, 6, text_label)
                return
            
            # 使用ThumbnailLabel显示缩略图（支持hover预览）
            if THUMBNAIL_WIDGETS_AVAILABLE:
                thumbnail = ThumbnailLabel(file_path, size=(120, 120))
                # 双击查看大图
                thumbnail.clicked.connect(lambda checked=False, r=row: self.on_table_cell_double_clicked(r, 6))
                
                # 创建容器居中显示
                container = QWidget()
                layout = QVBoxLayout(container)
                layout.setContentsMargins(0, 0, 0, 0)
                layout.setSpacing(2)
                layout.addWidget(thumbnail, alignment=Qt.AlignmentFlag.AlignCenter)
                
                # 如果有多张图片，显示数量标识
                if len(actual_filenames) > 1:
                    count_label = QLabel(f"📸 共{len(actual_filenames)}张")
                    count_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
                    count_label.setStyleSheet("""
                        background-color: #1976d2;
                        color: white;
                        border-radius: 3px;
                        padding: 2px 8px;
                        font-size: 11px;
                        font-weight: bold;
                    """)
                    count_label.setToolTip(f"点击查看全部{len(actual_filenames)}张图片")
                    layout.addWidget(count_label, alignment=Qt.AlignmentFlag.AlignCenter)
                
                self.prompt_table.setCellWidget(row, 6, container)
                logging.info(f"缩略图加载成功（支持hover）: {filename}（共{len(actual_filenames)}张）")
            else:
                # 降级：使用QIcon方式
                item = self.prompt_table.item(row, 6)
                if not item:
                    return
                    
                pixmap = QPixmap(file_path)
                if not pixmap.isNull():
                    thumbnail_pixmap = pixmap.scaled(120, 120, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                    item.setIcon(QIcon(thumbnail_pixmap))
                    item.setText("")
                    item.setToolTip("双击查看大图")
                    logging.info(f"缩略图加载成功: {filename}")
                else:
                    item.setText("格式错误")
                    item.setToolTip(f"图片格式无法识别: {filename}")
                    item.setForeground(QColor("#d32f2f"))
            
        except Exception as e:
            error_msg = f"本地缩略图加载失败: {str(e)}"
            logging.error(error_msg)
            # 显示错误提示
            text_label = QLabel("加载失败")
            text_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            text_label.setStyleSheet("color: #d32f2f;")
            text_label.setToolTip(error_msg)
            self.prompt_table.setCellWidget(row, 6, text_label)
    
    def add_prompt(self):
        """添加新提示词"""
        try:
            # 日志记录
            logging.info("=== 添加新提示词 ===")
            
            # 检查必要的属性是否初始化
            if not hasattr(self, 'prompt_table_data'):
                logging.error("prompt_table_data 未初始化")
                QMessageBox.critical(self, "错误", "数据结构未初始化，请重启程序")
                return
            
            if not hasattr(self, 'prompt_table'):
                logging.error("prompt_table 未初始化")
                QMessageBox.critical(self, "错误", "表格未初始化，请重启程序")
                return
            
            # 生成新编号
            max_number = 0
            for data in self.prompt_table_data:
                try:
                    num = int(data.get('number', 0))
                    max_number = max(max_number, num)
                except (ValueError, TypeError) as e:
                    logging.warning(f"解析编号失败: {e}")
                    continue
            
            new_number = str(max_number + 1)
            logging.info(f"生成新编号: {new_number}")
            
            # 添加新行数据（包含所有必要的字段）
            new_data = {
                'number': new_number,
                'group_number': f'G{new_number}',
                'prompt': '新提示词',
                'video_prompt': '',
                'status': '等待中',
                'image_url': '',
                'error_msg': '',
                'original_image': None,
                'reference_images': []
            }
            
            logging.info(f"添加新数据: {new_data}")
            self.prompt_table_data.append(new_data)
            
            # 刷新表格
            logging.info("开始刷新表格...")
            self.refresh_prompt_table()
            logging.info("表格刷新完成")
            
            # 更新统计
            logging.info("更新统计...")
            self.update_prompt_stats()
            logging.info("统计更新完成")
            
            # 自动选中新添加的行
            new_row = len(self.prompt_table_data) - 1
            logging.info(f"选中新行: {new_row}")
            
            try:
                self.prompt_table.selectRow(new_row)
                # 使用QTimer延迟编辑，确保表格完全更新后再开始编辑
                QTimer.singleShot(100, lambda: self.edit_new_prompt_item(new_row))
            except Exception as select_error:
                logging.error(f"选中行失败（非致命错误）: {select_error}")
            
            logging.info("添加提示词完成")
            
        except Exception as e:
            error_msg = f"添加提示词失败: {str(e)}"
            logging.error(error_msg, exc_info=True)
            QMessageBox.critical(self, "错误", error_msg)
    
    def edit_new_prompt_item(self, row):
        """延迟编辑新添加的提示词项"""
        try:
            if 0 <= row < self.prompt_table.rowCount():
                item = self.prompt_table.item(row, 1)  # 提示词列
                if item:
                    self.prompt_table.editItem(item)
        except Exception as e:
            # 如果编辑失败，不要崩溃，只是记录错误
            print(f"编辑新项失败: {str(e)}")
    
    def delete_selected_prompts(self):
        """删除选中的提示词"""
        selected_rows = set()
        for item in self.prompt_table.selectedItems():
            selected_rows.add(item.row())
        
        if not selected_rows:
            QMessageBox.warning(self, "提示", "请先选择要删除的提示词")
            return
        
        reply = QMessageBox.question(
            self,
            "确认删除",
            f"确定要删除选中的 {len(selected_rows)} 个提示词吗？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        
        if reply == QMessageBox.StandardButton.Yes:
            # 从大到小删除，避免索引变化
            for row in sorted(selected_rows, reverse=True):
                if 0 <= row < len(self.prompt_table_data):
                    del self.prompt_table_data[row]
            
            self.refresh_prompt_table()
            self.update_prompt_stats()
    
    def on_table_cell_changed(self, row, column):
        """表格单元格内容改变"""
        try:
            if 0 <= row < len(self.prompt_table_data):
                item = self.prompt_table.item(row, column)
                if item:
                    if column == 0:  # 组编号列
                        self.prompt_table_data[row]['group_number'] = item.text().strip()
                    elif column == 2:  # 首帧提示词列
                        old_prompt = self.prompt_table_data[row]['prompt']
                        new_prompt = item.text().strip()
                        self.prompt_table_data[row]['prompt'] = new_prompt
                        
                        # 更新提示词编号映射
                        if old_prompt in self.prompt_numbers:
                            number = self.prompt_numbers.pop(old_prompt)
                            self.prompt_numbers[new_prompt] = number
                        
                        # 设置工具提示显示完整内容
                        item.setToolTip(new_prompt)
                        
                        # 调整行高以适应新内容
                        self.prompt_table.resizeRowToContents(row)
                        
                        # 如果文本很长，确保表格能正确显示
                        if len(new_prompt) > 100:  # 长文本时强制刷新
                            self.prompt_table.viewport().update()
                            
                    elif column == 3:  # 视频提示词列
                        new_video_prompt = item.text().strip()
                        self.prompt_table_data[row]['video_prompt'] = new_video_prompt
                        # 设置工具提示显示完整内容
                        item.setToolTip(new_video_prompt)
                        
                        # 调整行高以适应新内容
                        self.prompt_table.resizeRowToContents(row)
                        
                        # 如果文本很长，确保表格能正确显示
                        if len(new_video_prompt) > 100:  # 长文本时强制刷新
                            self.prompt_table.viewport().update()
        except Exception as e:
            logging.error(f"表格单元格改变处理失败 (行={row}, 列={column}): {e}", exc_info=True)
    
    def show_original_image(self, row):
        """显示原始图片大图预览"""
        if 0 <= row < len(self.prompt_table_data):
            data = self.prompt_table_data[row]
            image_path = data.get('original_image')
            if image_path:
                try:
                    if THUMBNAIL_WIDGETS_AVAILABLE:
                        from thumbnail_widgets import ImagePreviewDialog
                        dialog = ImagePreviewDialog(image_path, 
                                                   title=f"{data.get('group_number', '')} - 原始图片",
                                                   parent=self)
                        dialog.exec()
                    else:
                        QMessageBox.information(self, "原始图片", 
                                              f"原始图片路径：\n{image_path}\n\n请安装缩略图组件以查看预览")
                except Exception as e:
                    logging.error(f"显示原始图片失败: {e}", exc_info=True)
                    QMessageBox.critical(self, "错误", f"显示原始图片失败：\n{str(e)}")
    
    def manage_original_image(self, row):
        """管理原始图片（查看/替换）"""
        if 0 <= row < len(self.prompt_table_data):
            data = self.prompt_table_data[row]
            image_path = data.get('original_image')
            
            # 创建操作菜单
            if image_path:
                # 如果已有图片，提供查看和替换选项
                msg_box = QMessageBox(self)
                msg_box.setWindowTitle("原始图片管理")
                msg_box.setText(f"当前图片：{Path(image_path).name}\n\n请选择操作：")
                btn_view = msg_box.addButton("👁️ 查看图片", QMessageBox.ButtonRole.ActionRole)
                btn_replace = msg_box.addButton("🔄 替换图片", QMessageBox.ButtonRole.ActionRole)
                msg_box.addButton("❌ 取消", QMessageBox.ButtonRole.RejectRole)
                msg_box.exec()
                
                clicked = msg_box.clickedButton()
                
                if clicked == btn_view:
                    # 查看图片
                    self.show_original_image(row)
                    
                elif clicked == btn_replace:
                    # 替换图片
                    self.upload_original_image(row)
                    
            else:
                # 如果没有图片，直接上传
                self.upload_original_image(row)
    
    def upload_original_image(self, row):
        """上传原始图片"""
        if 0 <= row < len(self.prompt_table_data):
            data = self.prompt_table_data[row]
            
            # 选择图片文件
            file_path, _ = QFileDialog.getOpenFileName(
                self,
                "选择原始图片",
                "",
                "图片文件 (*.png *.jpg *.jpeg *.bmp *.gif *.webp);;所有文件 (*.*)"
            )
            
            if not file_path:
                return
            
            try:
                # 确保 original_frames 目录存在
                original_frames_dir = Path("original_frames")
                original_frames_dir.mkdir(exist_ok=True)
                
                # 生成新文件名
                import datetime
                timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
                group_number = data.get('group_number', data.get('number', 'unknown'))
                ext = Path(file_path).suffix
                new_filename = f"manual_{group_number}_{timestamp}{ext}"
                new_path = original_frames_dir / new_filename
                
                # 复制文件
                import shutil
                shutil.copy2(file_path, new_path)
                
                # 更新数据
                data['original_image'] = str(new_path)
                
                logging.info(f"已上传原始图片: {new_path}")
                
                # 刷新表格
                self.refresh_prompt_table()
                
                QMessageBox.information(self, "成功", f"原始图片已上传并保存到：\n{new_path}")
                
            except Exception as e:
                logging.error(f"上传原始图片失败: {e}", exc_info=True)
                QMessageBox.critical(self, "错误", f"上传失败：\n{str(e)}")
    
    def batch_auto_match(self):
        """批量自动匹配所有提示词"""
        try:
            # 检查依赖
            if not SMART_MATCHER_AVAILABLE:
                QMessageBox.warning(
                    self,
                    "功能不可用",
                    "智能匹配功能需要安装额外组件\n\n请确保 character_matcher.py 和 match_result_dialog.py 文件存在"
                )
                return
            
            if not CHARACTER_LIBRARY_AVAILABLE:
                QMessageBox.warning(
                    self,
                    "功能不可用",
                    "智能匹配需要角色库支持\n\n请先创建角色库并添加角色"
                )
                return
            
            # 检查是否有提示词
            if not self.prompt_table_data:
                QMessageBox.information(
                    self,
                    "无需匹配",
                    "当前没有任何提示词需要匹配。"
                )
                return
            
            # 确认批量匹配
            reply = QMessageBox.question(
                self,
                "确认批量匹配",
                f"🔍 即将对 {len(self.prompt_table_data)} 个提示词进行批量智能匹配\n\n"
                f"✅ 将自动提取角色名并匹配参考图\n"
                f"⚠️ 已有参考图的行将被覆盖\n\n"
                f"是否继续？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
            )
            
            if reply == QMessageBox.StandardButton.No:
                return
            
            # 创建进度对话框
            progress_dialog = BatchMatchDialog(len(self.prompt_table_data), self)
            progress_dialog.show()
            QApplication.processEvents()
            
            # 创建智能匹配器
            library = get_character_library()
            matcher = SmartMatcher(library)
            
            # 批量匹配
            for row, data in enumerate(self.prompt_table_data):
                # 检查是否取消
                if progress_dialog.is_cancelled():
                    break
                
                group_number = data.get('group_number', f'G{row+1}')
                prompt_text = data.get('prompt', '')
                
                # 跳过无效提示词
                if not prompt_text or prompt_text.startswith('[生成失败]'):
                    progress_dialog.update_progress(
                        row + 1,
                        skipped=True,
                        message=f"[{group_number}] ⏭️ 跳过：无效提示词"
                    )
                    QApplication.processEvents()
                    continue
                
                try:
                    # 执行匹配
                    progress_dialog.add_log(f"[{group_number}] 🔍 正在匹配: {prompt_text[:40]}...")
                    QApplication.processEvents()
                    
                    matches = matcher.match_prompt(prompt_text, max_results=5)
                    
                    if not matches:
                        progress_dialog.update_progress(
                            row + 1,
                            failed=True,
                            message=f"[{group_number}] ❌ 未找到匹配"
                        )
                        QApplication.processEvents()
                        continue
                    
                    # 自动选择匹配结果（不显示确认对话框）
                    image_paths = []
                    character_names = []
                    
                    for character, score, match_type in matches:
                        if character.image_paths:
                            image_paths.append(character.image_paths[0])
                            character_names.append(character.name)
                            # 更新使用统计
                            library.increment_character_usage(character.name)
                        
                        # 最多5张
                        if len(image_paths) >= 5:
                            break
                    
                    if image_paths:
                        # 更新参考图列表
                        data['reference_images'] = image_paths
                        
                        progress_dialog.update_progress(
                            row + 1,
                            success=True,
                            message=f"[{group_number}] ✅ 成功匹配: {', '.join(character_names)} ({len(image_paths)}张)"
                        )
                    else:
                        progress_dialog.update_progress(
                            row + 1,
                            failed=True,
                            message=f"[{group_number}] ❌ 无可用参考图"
                        )
                    
                except Exception as e:
                    logging.error(f"匹配第{row+1}行失败: {e}", exc_info=True)
                    progress_dialog.update_progress(
                        row + 1,
                        failed=True,
                        message=f"[{group_number}] ❌ 错误: {str(e)[:50]}"
                    )
                
                QApplication.processEvents()
            
            # 刷新表格
            self.refresh_prompt_table()
            
            # 等待用户关闭进度对话框
            progress_dialog.exec()
            
        except Exception as e:
            logging.error(f"批量自动匹配失败: {e}", exc_info=True)
            QMessageBox.critical(self, "错误", f"批量自动匹配失败：\n{str(e)}")
    
    def auto_match_characters(self, row):
        """自动匹配角色参考图"""
        if 0 <= row < len(self.prompt_table_data):
            data = self.prompt_table_data[row]
            
            try:
                # 检查依赖
                if not SMART_MATCHER_AVAILABLE:
                    QMessageBox.warning(
                        self,
                        "功能不可用",
                        "智能匹配功能需要安装额外组件\n\n请确保 character_matcher.py 和 match_result_dialog.py 文件存在"
                    )
                    return
                
                if not CHARACTER_LIBRARY_AVAILABLE:
                    QMessageBox.warning(
                        self,
                        "功能不可用",
                        "智能匹配需要角色库支持\n\n请先创建角色库并添加角色"
                    )
                    return
                
                # 获取提示词
                prompt_text = data.get('prompt', '')
                if not prompt_text or prompt_text.startswith('[生成失败]'):
                    QMessageBox.warning(
                        self,
                        "无法匹配",
                        "当前行没有有效的提示词，无法进行智能匹配。"
                    )
                    return
                
                # 创建智能匹配器
                library = get_character_library()
                matcher = SmartMatcher(library)
                
                # 显示进度提示
                from PyQt6.QtWidgets import QProgressDialog
                from PyQt6.QtCore import Qt
                progress = QProgressDialog("正在智能匹配角色...", "取消", 0, 0, self)
                progress.setWindowTitle("匹配中")
                progress.setWindowModality(Qt.WindowModality.WindowModal)
                progress.setMinimumDuration(0)
                progress.setCancelButton(None)  # 不显示取消按钮
                progress.show()
                QApplication.processEvents()
                
                # 执行匹配
                logging.info(f"开始智能匹配: 行{row+1}, 提示词: {prompt_text[:50]}...")
                try:
                    matches = matcher.match_prompt(prompt_text, max_results=5)
                finally:
                    progress.close()
                
                if not matches:
                    QMessageBox.information(
                        self,
                        "未找到匹配",
                        f"😔 未能从提示词中找到匹配的角色\n\n"
                        f"提示词: {prompt_text[:100]}...\n\n"
                        f"建议：\n"
                        f"1. 确保角色库中有相关角色\n"
                        f"2. 检查提示词中的角色名格式\n"
                        f"3. 为角色添加别名以提高匹配率"
                    )
                    return
                
                # 显示匹配结果确认对话框
                dialog = MatchResultDialog(matches, prompt_text, self)
                
                if dialog.exec() == QDialog.DialogCode.Accepted:
                    # 获取选中的参考图
                    image_paths = dialog.get_selected_image_paths()
                    selected_characters = dialog.get_selected_characters()
                    
                    if not image_paths:
                        QMessageBox.warning(
                            self,
                            "未选择角色",
                            "您没有选择任何角色，参考图未更新。"
                        )
                        return
                    
                    # 更新参考图列表
                    data['reference_images'] = image_paths
                    
                    # 更新角色使用统计
                    for character in selected_characters:
                        library.increment_character_usage(character.name)
                    
                    logging.info(f"{data.get('group_number')} 自动匹配成功: {len(image_paths)} 张参考图")
                    
                    # 刷新表格显示
                    self.refresh_prompt_table()
                    
                    # 提示用户
                    char_names = [c.name for c in selected_characters]
                    QMessageBox.information(
                        self,
                        "匹配成功",
                        f"✅ 智能匹配完成！\n\n"
                        f"匹配到的角色: {', '.join(char_names)}\n"
                        f"已添加 {len(image_paths)} 张参考图"
                    )
                
            except Exception as e:
                logging.error(f"自动匹配失败: {e}", exc_info=True)
                QMessageBox.critical(self, "错误", f"自动匹配失败：\n{str(e)}")
    
    def update_generated_images(self, row, new_image_paths):
        """
        更新生成图片列表（画廊对话框中用户删除或重新排序后）
        
        Args:
            row: 表格行号
            new_image_paths: 新的图片路径列表
        """
        if 0 <= row < len(self.prompt_table_data):
            data = self.prompt_table_data[row]
            
            # 提取文件名列表
            new_filenames = [os.path.basename(path) for path in new_image_paths]
            
            # 更新数据
            data['actual_filenames'] = new_filenames
            
            # 如果没有图片了，更新状态
            if not new_filenames:
                data['status'] = '等待中'
                data['image_url'] = ''
            
            # 刷新表格显示
            self.refresh_prompt_table()
            
            logging.info(f"已更新第{row+1}行的生成图片列表: {len(new_filenames)}张")
    
    def manage_reference_images(self, row):
        """管理参考图"""
        if 0 <= row < len(self.prompt_table_data):
            data = self.prompt_table_data[row]
            
            try:
                if not REFERENCE_DIALOG_AVAILABLE:
                    QMessageBox.warning(
                        self,
                        "功能不可用",
                        "参考图管理功能需要安装额外组件\n\n请确保 reference_dialog.py 文件存在"
                    )
                    return
                
                # 打开参考图管理对话框
                dialog = ReferenceImagesDialog(
                    data.get('group_number', data.get('number', '')),
                    data.get('reference_images', []),
                    self
                )
                
                if dialog.exec() == QDialog.DialogCode.Accepted:
                    # 更新参考图列表
                    new_references = dialog.get_reference_images()
                    data['reference_images'] = new_references
                    
                    logging.info(f"{data.get('group_number')} 参考图已更新: {len(new_references)} 张")
                    
                    # 刷新表格显示
                    self.refresh_prompt_table()
                    
                    # 提示用户
                    if new_references:
                        QMessageBox.information(
                            self,
                            "更新成功",
                            f"参考图已更新！\n\n当前共有 {len(new_references)} 张参考图"
                        )
                
            except Exception as e:
                logging.error(f"管理参考图失败: {e}", exc_info=True)
                QMessageBox.critical(self, "错误", f"管理参考图失败：\n{str(e)}")
    
    def on_table_cell_double_clicked(self, row, column):
        """表格单元格双击（适应新的7列结构）"""
        if column == 0:  # 组编号列
            # 允许直接编辑
            self.prompt_table.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked)
            self.prompt_table.editItem(self.prompt_table.item(row, column))
            self.prompt_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        
        elif column == 1:  # 原始图片列
            self.manage_original_image(row)
        
        elif column == 2:  # 首帧提示词列
            if 0 <= row < len(self.prompt_table_data):
                data = self.prompt_table_data[row]
                # 打开提示词编辑对话框
                dialog = PromptEditDialog(data['prompt'], data.get('group_number', data.get('number', '')), self)
                if dialog.exec() == QDialog.DialogCode.Accepted:
                    # 用户确认保存，更新数据
                    new_text = dialog.get_text()
                    if new_text != data['prompt']:
                        # 更新内部数据
                        old_prompt = data['prompt']
                        data['prompt'] = new_text
                        
                        # 更新提示词编号映射
                        if old_prompt in self.prompt_numbers:
                            number = self.prompt_numbers.pop(old_prompt)
                            self.prompt_numbers[new_text] = number
                        
                        # 刷新表格显示
                        self.refresh_prompt_table()
        
        elif column == 3:  # 视频提示词列 - 允许直接编辑
            # 临时启用编辑功能
            self.prompt_table.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked)
            self.prompt_table.editItem(self.prompt_table.item(row, column))
            # 编辑完成后恢复禁用状态（通过itemChanged信号处理）
            self.prompt_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        
        elif column == 4:  # 参考图列
            self.manage_reference_images(row)
        
        elif column == 6:  # 生成图片列（修改：从列5改为列6）
            if 0 <= row < len(self.prompt_table_data):
                data = self.prompt_table_data[row]
                if data['status'] == '成功':
                    # 获取所有生成的图片文件名
                    filenames = data.get('actual_filenames', [])
                    
                    if filenames:
                        # 构建完整路径
                        image_paths = [
                            os.path.join(self.save_path, f) 
                            for f in filenames
                            if os.path.exists(os.path.join(self.save_path, f))
                        ]
                        
                        if not image_paths:
                            QMessageBox.warning(self, "提示", "找不到生成的图片文件。")
                            return
                        
                        # 使用画廊对话框（如果可用）
                        if GALLERY_DIALOG_AVAILABLE:
                            dialog = ImageGalleryDialog(image_paths, parent=self)
                            # 连接信号：如果用户删除或重新排序了图片，更新数据
                            dialog.images_changed.connect(
                                lambda new_paths, r=row: self.update_generated_images(r, new_paths)
                            )
                            dialog.exec()
                        else:
                            # 回退到旧版对话框
                            dialog = ImageViewDialog(
                                data.get('number', data.get('group_number', '')), 
                                data['prompt'], 
                                self.save_path, 
                                self
                            )
                            dialog.exec()
                    else:
                        QMessageBox.warning(self, "提示", "没有生成的图片。")
    
    def get_image_data_map(self):
        """获取所有图片数据映射"""
        image_data_map = {}
        for cat, links in self.category_links.items():
            for link in links:
                if link['name']:
                    image_data_map[link['name']] = link
        return image_data_map
    
    def extract_image_names(self, prompt):
        """从提示词中提取图片名称"""
        image_names = []
        all_names = []
        
        # 收集所有图片名称
        for cat_links in self.category_links.values():
            for link in cat_links:
                name = link['name'].strip()
                if name:
                    all_names.append(name)
        
        # 按长度排序，优先匹配更长的名称
        all_names.sort(key=len, reverse=True)
        
        # 找到所有能匹配的图片名称
        for name in all_names:
            if name in prompt:
                image_names.append(name)
        
        return image_names
    
    def _convert_reference_to_data(self, reference_images):
        """
        将参考图列表转换为API需要的图片数据格式
        
        Args:
            reference_images: List[str] - 图片路径列表
            
        Returns:
            List[Dict] - 图片数据列表 [{'name': '图片名', 'path': '路径', 'url': ''}]
        """
        image_data_list = []
        
        for idx, img_path in enumerate(reference_images):
            if not img_path or not os.path.exists(img_path):
                logging.warning(f"参考图路径无效或不存在: {img_path}")
                continue
            
            # 提取文件名（不含扩展名）
            filename = os.path.basename(img_path)
            name_without_ext = os.path.splitext(filename)[0]
            
            image_data = {
                'name': name_without_ext,
                'path': img_path,
                'url': ''  # 本地文件，不需要URL
            }
            
            image_data_list.append(image_data)
            logging.info(f"  📎 参考图 {idx+1}: {filename}")
        
        return image_data_list
    
    def _validate_reference_images(self, reference_images):
        """
        验证参考图有效性
        
        Args:
            reference_images: List[str] - 图片路径列表
            
        Returns:
            Tuple[List[str], List[str]] - (有效图片列表, 无效图片信息列表)
        """
        valid_images = []
        invalid_images = []
        
        for img_path in reference_images:
            if not img_path:
                continue
            
            # 检查文件存在
            if not os.path.exists(img_path):
                invalid_images.append(f"{os.path.basename(img_path)} (文件不存在)")
                continue
            
            # 检查文件大小
            try:
                file_size = os.path.getsize(img_path)
                if file_size > 10 * 1024 * 1024:  # 超过10MB
                    invalid_images.append(f"{os.path.basename(img_path)} (文件过大: {file_size//1024//1024}MB)")
                    continue
                
                # 检查图片格式
                from PIL import Image
                with Image.open(img_path) as img:
                    img.verify()  # 验证图片完整性
                
                valid_images.append(img_path)
                
            except Exception as e:
                invalid_images.append(f"{os.path.basename(img_path)} (格式错误: {str(e)[:30]})")
        
        return valid_images, invalid_images
    
    def _get_from_image_library(self, prompt, image_data_map):
        """
        从图片库获取图片数据（旧系统）
        
        Args:
            prompt: str - 提示词
            image_data_map: Dict - 图片数据映射
            
        Returns:
            List[Dict] - 图片数据列表
        """
        image_names = self.extract_image_names(prompt)
        image_data_list = []
        
        for name in image_names:
            if name in image_data_map:
                image_data_list.append(image_data_map[name])
                logging.info(f"  📚 图片库: {name}")
            else:
                logging.warning(f"  ⚠️ 未找到图片数据: {name}")
        
        return image_data_list
    
    def start_generation(self):
        """开始生成图片"""
        logging.info("=" * 80)
        logging.info("🚀 START_GENERATION 被调用")
        logging.info("=" * 80)
        
        # 检查配置
        logging.info(f"检查配置 - API密钥: {'已配置' if self.api_key else '未配置'}")
        if not self.api_key:
            logging.warning("API密钥未配置，终止生成")
            QMessageBox.warning(self, "配置不完整", "请先在设置中心配置API密钥")
            return
        
        logging.info(f"检查配置 - 保存路径: {self.save_path if self.save_path else '未配置'}")
        if not self.save_path:
            logging.warning("保存路径未配置，终止生成")
            QMessageBox.warning(self, "配置不完整", "请先在设置中心设置保存路径")
            return
        
        # 检查是否有提示词
        logging.info(f"检查提示词 - 表格数据行数: {len(self.prompt_table_data)}")
        if not self.prompt_table_data:
            logging.warning("没有提示词数据，终止生成")
            QMessageBox.warning(self, "提示", "请先添加提示词或导入CSV文件")
            return
        
        logging.info("保存配置...")
        self.save_config()
        logging.info("配置保存完成")
        
        # 获取提示词 - 只处理等待中的提示词
        logging.info("开始筛选等待中的提示词...")
        prompts = []
        original_prompts = []
        
        # 只获取状态为'等待中'的提示词
        for idx, data in enumerate(self.prompt_table_data):
            status = data.get('status', '等待中')
            logging.info(f"  行{idx}: 状态={status}, 提示词={data.get('prompt', '')[:50]}...")
            if status == '等待中':
                prompts.append(data['prompt'])
                original_prompts.append(data['prompt'])
        
        logging.info(f"筛选完成 - 等待中的提示词数量: {len(prompts)}")
        
        # 检查是否有需要生成的提示词
        if not prompts:
            logging.warning("没有等待中的提示词，终止生成")
            QMessageBox.information(self, "提示", "没有需要生成的新提示词！\n\n所有提示词都已生成完成或正在生成中。")
            return
            
        # 刷新表格显示
        logging.info("刷新表格显示...")
        self.refresh_prompt_table()
        logging.info("表格刷新完成")
        
        # 添加风格提示词和图片比例
        style_content = ""
        if self.custom_style_content.strip():
            style_content = self.custom_style_content.strip()
            if self.current_style and self.current_style in self.style_library:
                self.style_library[self.current_style]['usage_count'] = self.style_library[self.current_style].get('usage_count', 0) + 1
        elif self.current_style and self.current_style in self.style_library:
            style_content = self.style_library[self.current_style]['content'].strip()
            self.style_library[self.current_style]['usage_count'] = self.style_library[self.current_style].get('usage_count', 0) + 1
        
        ratio = self.image_ratio
        
        # 处理每个提示词
        processed_prompts = []
        for p in prompts:
            if f"图片比例【{ratio}】" not in p:
                if style_content and style_content not in p:
                    p = f"{p} {style_content}"
                p = f"{p} 图片比例【{ratio}】"
            processed_prompts.append(p)
        
        prompts = processed_prompts
        
        # 设置计数器（保持兼容性）
        self.total_images = len(prompts)
        self.completed_images = 0
        
        # 记录开始时间（用于性能统计）
        self.generation_start_time = time.time()
        
        # 显示整体进度
        self.overall_progress_bar.setVisible(True)
        self.overall_progress_label.setText(f"🚀 异步生成 {len(prompts)} 张新图片...")
        
        # 更新进度显示
        self.update_generation_progress()
        
        # 更新按钮状态（但不禁用，允许继续添加新提示词）
        self.generate_button.setText("🚀 继续生成新增")
        
        # 记录异步性能信息
        logging.info(f"=== 异步生成开始 ===")
        logging.info(f"并发任务数: {self.max_concurrent_tasks}")
        logging.info(f"待生成图片数: {len(prompts)}")
        logging.info(f"预计性能提升: {min(len(prompts), self.max_concurrent_tasks)}x")
        
        # 获取图片数据映射
        logging.info("获取图片数据映射...")
        try:
            image_data_map = self.get_image_data_map()
            logging.info(f"图片数据映射获取成功，包含 {len(image_data_map)} 个图片")
        except Exception as e:
            logging.error(f"获取图片数据映射失败: {e}", exc_info=True)
            QMessageBox.critical(self, "错误", f"获取图片数据失败: {str(e)}")
            return
        
        # 设置生成状态
        self.generation_in_progress = True
        self.generation_paused = False
        self.pending_generation_tasks = []
        
        # 启用暂停按钮，禁用恢复按钮
        self.pause_generation_button.setEnabled(True)
        self.resume_generation_button.setEnabled(False)
        self.generate_button.setEnabled(False)
        
        # 为每个提示词创建任务
        logging.info(f"开始为 {len(prompts)} 个提示词创建任务...")
        for i, prompt in enumerate(prompts):
            logging.info(f"--- 处理提示词 {i+1}/{len(prompts)} ---")
            logging.info(f"提示词内容: {prompt[:100]}...")
            
            # 获取对应的行数据
            original_prompt = original_prompts[i]
            row_data = None
            for data in self.prompt_table_data:
                if data['prompt'] == original_prompt and data['status'] == '等待中':
                    row_data = data
                    break
            
            # 获取参考图（优先级1：任务专属参考图）
            image_data_list = []
            reference_images = row_data.get('reference_images', []) if row_data else []
            
            try:
                if reference_images:
                    logging.info(f"🎨 检测到任务专属参考图: {len(reference_images)} 张")
                    
                    # 验证参考图
                    valid_refs, invalid_refs = self._validate_reference_images(reference_images)
                    
                    if invalid_refs:
                        logging.warning(f"⚠️ 发现无效参考图: {invalid_refs}")
                    
                    if valid_refs:
                        # 使用有效的参考图
                        image_data_list = self._convert_reference_to_data(valid_refs)
                        logging.info(f"✅ 使用任务专属参考图: {len(valid_refs)}/{len(reference_images)} 张有效")
                    else:
                        # 所有参考图都无效，降级到图片库
                        logging.warning(f"⚠️ 参考图全部无效，降级使用图片库")
                        image_data_list = self._get_from_image_library(prompt, image_data_map)
                else:
                    # 无专属参考图，使用图片库（优先级2：图片库系统）
                    logging.info(f"ℹ️ 无专属参考图，使用图片库系统")
                    image_data_list = self._get_from_image_library(prompt, image_data_map)
                    
            except Exception as e:
                # 异常时降级到图片库
                logging.error(f"❌ 处理参考图失败: {e}，降级使用图片库")
                try:
                    image_data_list = self._get_from_image_library(prompt, image_data_map)
                except Exception as e2:
                    logging.error(f"❌ 图片库也失败: {e2}，使用空列表")
                    image_data_list = []
            
            # 总结使用的参考图
            if image_data_list:
                logging.info(f"📸 最终使用参考图数量: {len(image_data_list)}")
            else:
                logging.info(f"📸 无参考图")
            
            # 获取对应的编号
            number = self.prompt_numbers.get(original_prompt, str(i + 1))
            logging.info(f"编号: {number}")
            
            # 创建任务对象
            task = {
                'prompt': prompt,
                'image_data_list': image_data_list,
                'number': number,
                'idx': i,
                'original_prompt': original_prompt
            }
            self.pending_generation_tasks.append(task)
        
        # 开始处理第一个任务
        self._continue_pending_generation()
        
        logging.info("=" * 80)
        logging.info("所有任务已创建完成，开始处理")
        logging.info("=" * 80)
    
    def start_regenerate_selected(self):
        """重新生成选中的提示词"""
        # 获取选中的行
        selected_rows = set()
        for item in self.prompt_table.selectedItems():
            selected_rows.add(item.row())
        
        if not selected_rows:
            QMessageBox.warning(self, "提示", "请先选择要重新生成的提示词")
            return
        
        # 确认操作
        selected_count = len(selected_rows)
        reply = QMessageBox.question(
            self, 
            "确认重新生成", 
            f"确定要重新生成选中的 {selected_count} 个提示词吗？\n\n这将重置选中提示词的状态并重新开始生成。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes
        )
        
        if reply != QMessageBox.StandardButton.Yes:
            return
        
        # 检查配置
        if not self.api_key:
            QMessageBox.warning(self, "配置不完整", "请先在设置中心配置API密钥")
            return
        
        if not self.save_path:
            QMessageBox.warning(self, "配置不完整", "请先在设置中心设置保存路径")
            return
        
        self.save_config()
        
        # 获取选中的提示词数据
        selected_prompts = []
        selected_original_prompts = []
        
        # 按行号排序，确保顺序一致
        for row in sorted(selected_rows):
            if row < len(self.prompt_table_data):
                data = self.prompt_table_data[row]
                selected_prompts.append(data['prompt'])
                selected_original_prompts.append(data['prompt'])
                
                # 重置选中提示词的状态
                data['status'] = '等待中'
                data['image_url'] = ''
                data['error_msg'] = ''
        
        if not selected_prompts:
            QMessageBox.warning(self, "错误", "没有找到有效的提示词数据")
            return
        
        # 刷新表格显示
        self.refresh_prompt_table()
        
        # 添加风格提示词和图片比例
        style_content = ""
        if self.custom_style_content.strip():
            style_content = self.custom_style_content.strip()
            if self.current_style and self.current_style in self.style_library:
                self.style_library[self.current_style]['usage_count'] = self.style_library[self.current_style].get('usage_count', 0) + 1
        elif self.current_style and self.current_style in self.style_library:
            style_content = self.style_library[self.current_style]['content'].strip()
            self.style_library[self.current_style]['usage_count'] = self.style_library[self.current_style].get('usage_count', 0) + 1
        
        ratio = self.image_ratio
        
        # 处理每个提示词
        processed_prompts = []
        for p in selected_prompts:
            if f"图片比例【{ratio}】" not in p:
                if style_content and style_content not in p:
                    p = f"{p} {style_content}"
                p = f"{p} 图片比例【{ratio}】"
            processed_prompts.append(p)
        
        selected_prompts = processed_prompts
        
        # 设置计数器
        self.total_images = len(selected_prompts)
        self.completed_images = 0
        
        # 记录开始时间（用于性能统计）
        self.generation_start_time = time.time()
        
        # 显示整体进度
        self.overall_progress_bar.setVisible(True)
        self.overall_progress_label.setText(f"🔄 重新生成选中的 {len(selected_prompts)} 张图片...")
        
        # 更新进度显示
        self.update_generation_progress()
        
        # 更新按钮状态
        self.regenerate_selected_button.setText("🔄 生成中...")
        self.regenerate_selected_button.setEnabled(False)
        
        # 记录异步性能信息
        logging.info(f"=== 重新生成选中项开始 ===")
        logging.info(f"并发任务数: {self.max_concurrent_tasks}")
        logging.info(f"选中图片数: {len(selected_prompts)}")
        logging.info(f"预计性能提升: {min(len(selected_prompts), self.max_concurrent_tasks)}x")
        
        # 获取图片数据映射
        image_data_map = self.get_image_data_map()
        
        # 为每个选中的提示词创建异步任务
        for i, prompt in enumerate(selected_prompts):
            # 从提示词中提取图片名称
            image_names = self.extract_image_names(prompt)
            
            # 获取对应的图片数据
            image_data_list = []
            for name in image_names:
                if name in image_data_map:
                    image_data_list.append(image_data_map[name])
            
            # 获取对应的编号
            original_prompt = selected_original_prompts[i]
            number = self.prompt_numbers.get(original_prompt, str(sorted(selected_rows)[i] + 1))
            
            # 创建异步任务
            self.run_async_worker(prompt, image_data_list, number, sorted(selected_rows)[i], original_prompt)
    
    def start_regenerate_all(self):
        """重新生成全部提示词"""
        # 确认操作
        reply = QMessageBox.question(
            self, 
            "确认重新生成", 
            "确定要重新生成全部提示词吗？\n\n这将重置所有状态并重新开始生成。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        
        if reply != QMessageBox.StandardButton.Yes:
            return
        
        # 检查配置
        if not self.api_key:
            QMessageBox.warning(self, "配置不完整", "请先在设置中心配置API密钥")
            return
        
        if not self.save_path:
            QMessageBox.warning(self, "配置不完整", "请先在设置中心设置保存路径")
            return
        
        # 检查是否有提示词
        if not self.prompt_table_data:
            QMessageBox.warning(self, "提示", "请先添加提示词或导入CSV文件")
            return
        
        self.save_config()
        
        # 获取所有提示词并重置状态
        prompts = []
        original_prompts = []
        
        # 重置所有状态
        for data in self.prompt_table_data:
            data['status'] = '等待中'
            data['image_url'] = ''
            data['error_msg'] = ''
            prompts.append(data['prompt'])
            original_prompts.append(data['prompt'])
            
        # 刷新表格显示
        self.refresh_prompt_table()
        
        # 添加风格提示词和图片比例
        style_content = ""
        if self.custom_style_content.strip():
            style_content = self.custom_style_content.strip()
            if self.current_style and self.current_style in self.style_library:
                self.style_library[self.current_style]['usage_count'] = self.style_library[self.current_style].get('usage_count', 0) + 1
        elif self.current_style and self.current_style in self.style_library:
            style_content = self.style_library[self.current_style]['content'].strip()
            self.style_library[self.current_style]['usage_count'] = self.style_library[self.current_style].get('usage_count', 0) + 1
        
        ratio = self.image_ratio
        
        # 处理每个提示词
        processed_prompts = []
        for p in prompts:
            if f"图片比例【{ratio}】" not in p:
                if style_content and style_content not in p:
                    p = f"{p} {style_content}"
                p = f"{p} 图片比例【{ratio}】"
            processed_prompts.append(p)
        
        prompts = processed_prompts
        
        # 设置计数器（保持兼容性）
        self.total_images = len(prompts)
        self.completed_images = 0
        
        # 显示整体进度
        self.overall_progress_bar.setVisible(True)
        self.overall_progress_label.setText(f"开始重新生成 {len(prompts)} 张图片...")
        
        # 更新进度显示
        self.update_generation_progress()
        
        # 重新生成全部时禁用按钮（避免冲突）
        self.generate_button.setEnabled(False)
        self.generate_button.setText("⏸️ 重新生成中...")
        self.regenerate_all_button.setEnabled(False)
        self.regenerate_all_button.setText("🔄 重新生成中...")
        
        # 获取图片数据映射
        image_data_map = self.get_image_data_map()
        
        # 为每个提示词创建工作线程
        for i, prompt in enumerate(prompts):
            # 从提示词中提取图片名称
            image_names = self.extract_image_names(prompt)
            
            # 获取对应的图片数据
            image_data_list = []
            for name in image_names:
                if name in image_data_map:
                    image_data_list.append(image_data_map[name])
            
            # 获取对应的编号
            original_prompt = original_prompts[i]
            number = self.prompt_numbers.get(original_prompt, str(i + 1))
            
            # 创建异步任务
            self.run_async_worker(prompt, image_data_list, number, i, original_prompt)
    
    def handle_progress(self, prompt, status, original_prompt):
        """处理进度更新"""
        # 找到对应的数据行
        for data in self.prompt_table_data:
            if data['prompt'] == original_prompt:
                if "重试" in status:
                    data['status'] = status
                else:
                    data['status'] = '生成中'
                break
        
        # 刷新表格显示
        self.refresh_prompt_table()
    
    def handle_success(self, prompt, image_url, number, index, original_prompt):
        """处理成功（支持多张图片）"""
        # 解析多个图片URL（使用|||分隔符）
        image_urls = image_url.split("|||") if "|||" in image_url else [image_url]
        logging.info(f"✅ 收到 {len(image_urls)} 张图片URL")
        
        # 找到对应的数据行并更新为下载中状态
        actual_number = number  # 默认使用传入的编号
        found = False
        for data in self.prompt_table_data:
            if data['prompt'] == original_prompt:
                data['status'] = '下载中'
                data['image_url'] = image_url  # 保存所有URL
                data['image_urls'] = image_urls  # 保存URL列表
                data['downloaded_files'] = []  # 初始化已下载文件列表
                data['error_msg'] = ''
                actual_number = data['number']  # 使用表格中的编号
                found = True
                break
        
        # 存储图片信息
        self.generated_images[prompt] = image_url
        
        # 刷新表格显示（显示下载中状态）
        self.refresh_prompt_table()
        
        # 自动保存所有图片（异步下载）
        if self.save_path:
            # 为每张图片创建下载任务
            for idx, url in enumerate(image_urls):
                suffix = f"-{idx+1}" if len(image_urls) > 1 else ""  # 多张图片添加序号
                try:
                    loop = self.get_or_create_event_loop()
                    future = asyncio.run_coroutine_threadsafe(
                        self.download_image_async(url, f"{actual_number}{suffix}", original_prompt, idx, len(image_urls)),
                        loop
                    )
                    # 添加完成回调
                    future.add_done_callback(lambda f, op=original_prompt, i=idx, total=len(image_urls): 
                                            self._handle_download_complete(f, op, i, total))
                except Exception as e:
                    logging.error(f"创建下载任务失败: {e}")
                    if idx == len(image_urls) - 1:  # 只在最后一张失败时标记
                        self.mark_download_failed(original_prompt, str(e))
        else:
            # 如果没有保存路径，直接设为成功
            self.mark_download_complete(original_prompt)
        
        # 动态计算当前任务状态
        self.update_generation_progress()
        
        # 检查是否当前批次全部完成
        self.check_generation_completion()
    
    def _handle_download_complete(self, future, original_prompt, image_index, total_images):
        """处理异步下载完成的回调（支持多张图片）"""
        try:
            result = future.result()
            if result:
                success, data, idx = result
                
                # 找到对应的数据行
                for row_data in self.prompt_table_data:
                    if row_data['prompt'] == original_prompt:
                        if 'downloaded_files' not in row_data:
                            row_data['downloaded_files'] = []
                        
                        if success:
                            # 成功，data是文件名
                            logging.info(f"下载完成回调：第{idx+1}/{total_images}张成功，文件名={data}")
                            row_data['downloaded_files'].append(data)
                            
                            # 检查是否所有图片都下载完成
                            if len(row_data['downloaded_files']) >= total_images:
                                logging.info(f"所有{total_images}张图片下载完成")
                                # 使用信号确保在主线程中执行
                                files_string = "|||".join(row_data['downloaded_files'])
                                self.download_complete_signal.emit(original_prompt, files_string)
                        else:
                            # 失败，data是错误信息
                            logging.error(f"下载完成回调：第{idx+1}/{total_images}张失败，错误={data}")
                            # 如果是最后一张失败，或者已经有部分成功
                            if idx == total_images - 1 or len(row_data['downloaded_files']) > 0:
                                if row_data['downloaded_files']:
                                    # 部分成功
                                    files_string = "|||".join(row_data['downloaded_files'])
                                    self.download_complete_signal.emit(original_prompt, files_string)
                                else:
                                    # 全部失败
                                    self.download_failed_signal.emit(original_prompt, data)
                        break
            else:
                logging.error(f"下载完成回调：result为None")
        except Exception as e:
            logging.error(f"处理下载完成回调时出错: {e}")
            self.download_failed_signal.emit(original_prompt, str(e))
    
    def get_unique_filename(self, number, save_path):
        """生成不重复的文件名"""
        base_filename = f"{number}.png"
        base_path = os.path.join(save_path, base_filename)
        
        # 如果文件不存在，直接使用基础文件名
        if not os.path.exists(base_path):
            return base_filename
        
        # 如果文件存在，添加后缀直到找到不重复的名称
        counter = 2
        while True:
            new_filename = f"{number}-{counter}.png"
            new_path = os.path.join(save_path, new_filename)
            if not os.path.exists(new_path):
                return new_filename
            counter += 1
    
    async def download_image_async(self, image_url, number, original_prompt, image_index=0, total_images=1):
        """异步下载图片到本地，返回(success, filename_or_error, image_index)"""
        try:
            logging.info(f"开始下载第 {image_index+1}/{total_images} 张图片")
            # 确保保存目录存在
            os.makedirs(self.save_path, exist_ok=True)
            
            # 生成不重复的文件名
            filename = self.get_unique_filename(number, self.save_path)
            file_path = os.path.join(self.save_path, filename)
            
            # 使用aiohttp异步下载图片
            ssl_context = setup_ssl_context()
            connector = aiohttp.TCPConnector(ssl=ssl_context)
            timeout = aiohttp.ClientTimeout(total=300)  # 5分钟超时
            
            async with aiohttp.ClientSession(timeout=timeout, connector=connector, trust_env=True) as session:
                async with session.get(image_url) as response:
                    if response.status == 200:
                        # 使用aiofiles异步写入文件
                        import aiofiles
                        async with aiofiles.open(file_path, 'wb') as f:
                            async for chunk in response.content.iter_chunked(8192):
                                await f.write(chunk)
                        
                        logging.info(f"图片下载成功 ({image_index+1}/{total_images}): {filename}")
                        return (True, filename, image_index)  # 返回成功、文件名和索引
                    else:
                        error_msg = f"HTTP {response.status}"
                        logging.error(f"图片下载失败 - {error_msg}: {image_url}")
                        return (False, error_msg, image_index)  # 返回失败、错误信息和索引
                        
        except Exception as e:
            error_msg = f"保存图片失败: {str(e)}"
            logging.error(error_msg)
            return (False, error_msg, image_index)  # 返回失败、错误信息和索引
    
    def find_actual_image_file(self, image_number, save_path):
        """查找实际的图片文件名"""
        import os
        
        # 只查找基础文件名
        base_filename = f"{image_number}.png"
        base_file_path = os.path.join(save_path, base_filename)
        
        # 检查基础文件名是否存在
        if os.path.exists(base_file_path):
            return base_filename
        
        return None
    

    def mark_download_complete(self, original_prompt, actual_filename=None):
        """标记下载完成（支持多个文件）"""
        logging.info(f"mark_download_complete被调用，参数: {original_prompt}, 实际文件名: {actual_filename}")
        found = False
        for data in self.prompt_table_data:
            if data['prompt'] == original_prompt:
                logging.info(f"找到匹配的提示词，更新状态为成功")
                data['status'] = '成功'
                # 保存实际文件名用于缩略图加载（支持多个文件）
                if actual_filename:
                    # 如果是多个文件，分割后保存
                    if "|||" in actual_filename:
                        data['actual_filenames'] = actual_filename.split("|||")
                        data['actual_filename'] = data['actual_filenames'][0]  # 兼容：第一张作为主文件
                    else:
                        data['actual_filename'] = actual_filename
                        data['actual_filenames'] = [actual_filename]
                found = True
                break
        if not found:
            logging.warning(f"未找到匹配的提示词: {original_prompt}")
            logging.info(f"当前表格中的提示词: {[data['prompt'] for data in self.prompt_table_data]}")
        self.refresh_prompt_table()
        self.update_generation_progress()
        self.check_generation_completion()
    
    def mark_download_failed(self, original_prompt, error_msg):
        """标记下载失败"""
        for data in self.prompt_table_data:
            if data['prompt'] == original_prompt:
                data['status'] = '失败'
                data['error_msg'] = f"下载失败: {error_msg}"
                break
        self.refresh_prompt_table()
        self.update_generation_progress()
        self.check_generation_completion()
    
    def refresh_thumbnail_for_number(self, number):
        """刷新指定编号的缩略图显示"""
        for row, data in enumerate(self.prompt_table_data):
            if data['number'] == number and data['status'] == '成功':
                self.load_and_set_thumbnail(row, number)
                break
    

    
    def refresh_table_after_download(self, number):
        """图片下载完成后刷新表格显示"""
        logging.info(f"开始刷新编号 {number} 的表格显示")
        
        # 找到对应的行并刷新整行
        for row, data in enumerate(self.prompt_table_data):
            if str(data['number']) == str(number):
                logging.info(f"找到对应行 {row}，状态: {data['status']}")
                if data['status'] == '成功':
                    # 刷新图片显示
                    self.update_image_display(row, data)
                break
    
    def handle_error(self, prompt, error, index, original_prompt):
        """处理错误"""
        # 找到对应的数据行并更新
        for data in self.prompt_table_data:
            if data['prompt'] == original_prompt:
                data['status'] = '失败'
                data['image_url'] = ''
                data['error_msg'] = error
                break
        
        # 刷新表格显示
        self.refresh_prompt_table()
        
        # 记录错误
        logging.error(f"生成图片 {index+1} 失败:")
        logging.error(f"提示词: {prompt}")
        logging.error(f"错误信息: {error}")
        
        # 动态计算当前任务状态
        self.update_generation_progress()
        
        # 检查是否当前批次全部完成
        self.check_generation_completion()
    
    def update_generation_progress(self):
        """动态更新生成进度"""
        # 统计各种状态的任务数量
        waiting_count = len([data for data in self.prompt_table_data if data.get('status', '等待中') == '等待中'])
        generating_count = len([data for data in self.prompt_table_data if data.get('status', '') == '生成中' or '重试' in data.get('status', '')])
        success_count = len([data for data in self.prompt_table_data if data.get('status', '') == '成功'])
        failed_count = len([data for data in self.prompt_table_data if data.get('status', '') == '失败'])
        
        total_tasks = len(self.prompt_table_data)
        completed_tasks = success_count + failed_count
        
        # 更新进度条
        if total_tasks > 0:
            self.overall_progress_bar.setMaximum(total_tasks)
            self.overall_progress_bar.setValue(completed_tasks)
            
            # 更新进度标签
            if generating_count > 0:
                self.overall_progress_label.setText(f"进行中: 等待{waiting_count}个 | 生成中{generating_count}个 | 已完成{success_count}个 | 失败{failed_count}个")
            else:
                self.overall_progress_label.setText(f"已处理 {completed_tasks}/{total_tasks} 个任务 | 成功{success_count}个 | 失败{failed_count}个")
    
    def check_generation_completion(self):
        """检查生成是否完成"""
        # 检查是否还有正在生成或等待中的任务
        active_tasks = [data for data in self.prompt_table_data 
                       if data.get('status', '等待中') in ['等待中', '生成中', '下载中'] or '重试' in data.get('status', '')]
        
        # 如果没有活跃任务，说明当前批次已完成
        if not active_tasks:
            # 检查是否有任何按钮处于禁用状态（说明有生成任务在进行）
            if (not self.generate_button.isEnabled() or 
                not self.regenerate_selected_button.isEnabled() or 
                not self.regenerate_all_button.isEnabled()):
                self.generation_finished()
    
    def generation_finished(self):
        """生成完成"""
        self.generate_button.setEnabled(True)
        self.generate_button.setText("🚀 智能生成(仅新增)")
        self.regenerate_selected_button.setEnabled(True)
        self.regenerate_selected_button.setText("🔄 重新生成选中")
        self.regenerate_all_button.setEnabled(True)
        self.regenerate_all_button.setText("🔄 重新生成全部")
        
        # 计算性能统计
        if hasattr(self, 'generation_start_time'):
            total_time = time.time() - self.generation_start_time
            avg_time = total_time / max(self.completed_images, 1)
            
            # 记录异步性能日志
            logging.info(f"=== 异步生成完成 ===")
            logging.info(f"总耗时: {total_time:.2f}秒")
            logging.info(f"平均每张: {avg_time:.2f}秒")
            logging.info(f"并发任务数: {self.max_concurrent_tasks}")
            logging.info(f"理论加速比: {min(self.total_images, self.max_concurrent_tasks)}x")
        
        # 统计结果
        success_count = len([data for data in self.prompt_table_data if data['status'] == '成功'])
        failed_count = self.total_images - success_count
        
        # 更新状态显示
        self.overall_progress_label.setText(f"🎉 生成完成！成功: {success_count} 张，失败: {failed_count} 张")
        
        # 播放完成提示音
        self.play_completion_sound()
    
    def check_default_config(self):
        """检查并创建默认配置文件"""
        config_path = APP_PATH / 'config.json'
        if not config_path.exists():
            default_config = {
                'api_key': '',
                'api_platform': '云雾',
                'thread_count': 5,
                'retry_count': 3,
                'save_path': '',
                'image_ratio': '3:2',
                'style_library': {
                    '超写实风格': {
                        'name': '超写实风格',
                        'content': '极致的超写实主义照片风格，画面呈现出顶级数码单反相机（如佳能EOS R5）搭配高质量定焦镜头（如85mm f/1.2）的拍摄效果。明亮、均匀，光影过渡微妙且真实，无明显阴影。绝对真实的全彩照片，无任何色彩滤镜。色彩如同在D65标准光源环境下拍摄，白平衡极其精准，所见即所得。色彩干净通透，类似于现代商业广告摄影风格。严禁任何形式的棕褐色调、复古滤镜或暖黄色偏色。画面高度细腻，细节极其丰富，达到8K分辨率的视觉效果。追求极致的清晰度和纹理表现，所有物体的材质质感都应逼真呈现，无噪点，无失真。',
                        'category': '摄影风格',
                        'created_time': '2024-01-01 12:00:00',
                        'usage_count': 0
                    },
                    '动漫风格': {
                        'name': '动漫风格',
                        'content': '二次元动漫风格，色彩鲜艳饱满，线条清晰，具有典型的日式动漫美学特征。人物造型精致，表情生动，背景细腻。',
                        'category': '插画风格',
                        'created_time': '2024-01-01 12:01:00',
                        'usage_count': 0
                    },
                    '油画风格': {
                        'name': '油画风格',
                        'content': '经典油画艺术风格，笔触丰富，色彩层次分明，具有厚重的质感和艺术气息。光影效果自然，构图典雅。',
                        'category': '艺术风格',
                        'created_time': '2024-01-01 12:02:00',
                        'usage_count': 0
                    }
                },
                'current_style': '',
                'custom_style_content': '',
                'window_geometry': {
                    'width': 1200,
                    'height': 800,
                    'x': 100,
                    'y': 100
                },
                'category_links': {},
                'key_library': {},
                'current_key_name': ''
            }
            with open(config_path, 'w', encoding='utf-8') as f:
                json.dump(default_config, f, indent=2, ensure_ascii=False)
    
    def load_config(self):
        """加载配置"""
        try:
            config_path = APP_PATH / 'config.json'
            with open(config_path, 'r', encoding='utf-8') as f:
                config = json.load(f)
                self.api_key = config.get('api_key', '')
                self.api_platform = config.get('api_platform', '云雾')
                self.thread_count = config.get('thread_count', 5)
                self.retry_count = config.get('retry_count', 3)
                self.save_path = config.get('save_path', '')
                self.image_ratio = config.get('image_ratio', '3:2')
                self.num_images = config.get('num_images', 2)  # 加载生成数量配置
                
                # 加载风格库
                self.style_library = config.get('style_library', {})
                self.current_style = config.get('current_style', '')
                self.custom_style_content = config.get('custom_style_content', '')
                
                # 加载图片分类链接
                self.category_links = config.get('category_links', {})
                
                # 加载密钥库
                self.key_library = config.get('key_library', {})
                self.current_key_name = config.get('current_key_name', '')
                
                # 加载视频处理相关配置
                self.google_api_key = config.get('google_api_key', '')
                self.video_scene_threshold = config.get('video_scene_threshold', 0.15)
                self.video_min_scene_length = config.get('video_min_scene_length', 15)
                self.video_prompt_template = config.get('video_prompt_template', '')
                self.video_ai_model = config.get('video_ai_model', 'models/gemini-2.5-pro')
                self.video_ai_temperature = config.get('video_ai_temperature', 0.4)
                self.video_interval = config.get('video_interval', 0.3)
                # 存储config以便子对话框访问
                self.config = config
                
                # 恢复窗口大小和位置
                window_geometry = config.get('window_geometry', {})
                if window_geometry:
                    width = window_geometry.get('width', 1200)
                    height = window_geometry.get('height', 800)
                    x = window_geometry.get('x', 100)
                    y = window_geometry.get('y', 100)
                    
                    self.resize(width, height)
                    self.move(x, y)
                
                # 刷新界面显示
                self.refresh_ui_after_settings()

        except FileNotFoundError:
            # 即使没有配置文件，也要刷新UI
            self.config = {}
            self.google_api_key = ''
            self.video_scene_threshold = 0.15
            self.video_min_scene_length = 15
            self.video_prompt_template = ''
            self.video_ai_model = 'models/gemini-2.5-pro'
            self.video_ai_temperature = 0.4
            self.video_interval = 0.3
            self.refresh_ui_after_settings()
        except Exception as e:
            # 即使配置加载失败，也要刷新UI
            self.config = {}
            self.google_api_key = ''
            self.video_scene_threshold = 0.15
            self.video_min_scene_length = 15
            self.video_prompt_template = ''
            self.video_ai_model = 'models/gemini-2.5-pro'
            self.video_ai_temperature = 0.4
            self.video_interval = 0.3
            self.refresh_ui_after_settings()
    
    def save_config(self):
        """保存配置"""
        if not self._init_done:
            return
        try:
            config = {
                'api_key': self.api_key,
                'api_platform': self.api_platform,
                'thread_count': self.thread_count,
                'retry_count': self.retry_count,
                'save_path': self.save_path,
                'image_ratio': self.image_ratio,
                'num_images': self.num_images,  # 保存生成数量配置
                'style_library': self.style_library,
                'current_style': self.current_style,
                'custom_style_content': self.custom_style_content,
                'window_geometry': {
                    'width': self.width(),
                    'height': self.height(),
                    'x': self.x(),
                    'y': self.y()
                },
                'category_links': self.category_links,
                'key_library': self.key_library,
                'current_key_name': self.current_key_name,
                # 视频处理相关配置
                'google_api_key': getattr(self, 'google_api_key', ''),
                'video_scene_threshold': getattr(self, 'video_scene_threshold', 0.15),
                'video_min_scene_length': getattr(self, 'video_min_scene_length', 15),
                'video_prompt_template': getattr(self, 'video_prompt_template', ''),
                'video_ai_model': getattr(self, 'video_ai_model', 'models/gemini-2.5-pro'),
                'video_ai_temperature': getattr(self, 'video_ai_temperature', 0.4),
                'video_interval': getattr(self, 'video_interval', 0.3)
            }
            
            # 记录视频配置
            api_key_value = getattr(self, 'google_api_key', '')
            logging.info(f"准备保存配置到 config.json:")
            logging.info(f"  - Google API Key: {'已设置' if api_key_value else '未设置'} ({len(api_key_value)} 字符)")
            logging.info(f"  - 场景阈值: {getattr(self, 'video_scene_threshold', 0.15)}")
            logging.info(f"  - AI模型: {getattr(self, 'video_ai_model', 'models/gemini-2.5-pro')}")
            
            config_path = APP_PATH / 'config.json'
            with open(config_path, 'w', encoding='utf-8') as f:
                json.dump(config, f, indent=2, ensure_ascii=False)
                f.flush()
                os.fsync(f.fileno())
            
            logging.info(f"配置已成功保存到: {config_path}")
        except Exception as e:
            pass
    
    def show_find_replace_dialog(self):
        """显示查找和替换对话框"""
        from PyQt6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QCheckBox, QDialogButtonBox
        
        dialog = QDialog(self)
        dialog.setWindowTitle("查找和替换 - 首帧提示词")
        dialog.setMinimumWidth(500)
        
        layout = QVBoxLayout(dialog)
        
        # 查找输入
        find_layout = QHBoxLayout()
        find_label = QLabel("查找:")
        find_label.setFixedWidth(60)
        self.find_input = QLineEdit()
        self.find_input.setPlaceholderText("输入要查找的文本...")
        find_layout.addWidget(find_label)
        find_layout.addWidget(self.find_input)
        layout.addLayout(find_layout)
        
        # 替换输入
        replace_layout = QHBoxLayout()
        replace_label = QLabel("替换为:")
        replace_label.setFixedWidth(60)
        self.replace_input = QLineEdit()
        self.replace_input.setPlaceholderText("输入替换后的文本...")
        replace_layout.addWidget(replace_label)
        replace_layout.addWidget(self.replace_input)
        layout.addLayout(replace_layout)
        
        # 选项
        self.case_sensitive_check = QCheckBox("区分大小写")
        layout.addWidget(self.case_sensitive_check)
        
        # 统计信息
        self.find_result_label = QLabel("")
        self.find_result_label.setStyleSheet("color: #666; padding: 10px 0;")
        layout.addWidget(self.find_result_label)
        
        # 按钮
        button_box = QDialogButtonBox()
        find_btn = button_box.addButton("查找", QDialogButtonBox.ButtonRole.ActionRole)
        replace_all_btn = button_box.addButton("全部替换", QDialogButtonBox.ButtonRole.ActionRole)
        cancel_btn = button_box.addButton("取消", QDialogButtonBox.ButtonRole.RejectRole)
        
        find_btn.clicked.connect(lambda: self.find_in_prompts(dialog))
        replace_all_btn.clicked.connect(lambda: self.replace_in_prompts(dialog))
        cancel_btn.clicked.connect(dialog.reject)
        
        layout.addWidget(button_box)
        
        dialog.exec()
    
    def find_in_prompts(self, dialog):
        """在提示词中查找"""
        find_text = self.find_input.text()
        if not find_text:
            self.find_result_label.setText("❌ 请输入要查找的文本")
            return
        
        case_sensitive = self.case_sensitive_check.isChecked()
        found_count = 0
        
        for data in self.prompt_table_data:
            prompt = data.get('prompt', '')
            if case_sensitive:
                if find_text in prompt:
                    found_count += 1
            else:
                if find_text.lower() in prompt.lower():
                    found_count += 1
        
        if found_count > 0:
            self.find_result_label.setText(f"✅ 找到 {found_count} 个匹配项")
        else:
            self.find_result_label.setText("❌ 未找到匹配项")
    
    def replace_in_prompts(self, dialog):
        """替换提示词中的文本"""
        find_text = self.find_input.text()
        replace_text = self.replace_input.text()
        
        if not find_text:
            QMessageBox.warning(dialog, "错误", "请输入要查找的文本")
            return
        
        case_sensitive = self.case_sensitive_check.isChecked()
        replaced_count = 0
        
        for data in self.prompt_table_data:
            prompt = data.get('prompt', '')
            if case_sensitive:
                if find_text in prompt:
                    data['prompt'] = prompt.replace(find_text, replace_text)
                    replaced_count += 1
            else:
                # 不区分大小写的替换
                import re
                pattern = re.compile(re.escape(find_text), re.IGNORECASE)
                new_prompt = pattern.sub(replace_text, prompt)
                if new_prompt != prompt:
                    data['prompt'] = new_prompt
                    replaced_count += 1
        
        if replaced_count > 0:
            self.refresh_prompt_table()
            QMessageBox.information(dialog, "成功", f"✅ 已替换 {replaced_count} 个匹配项")
            dialog.accept()
        else:
            QMessageBox.information(dialog, "提示", "未找到匹配项，没有进行替换")
    
    def ai_rewrite_prompts(self):
        """AI改写提示词（占位功能）"""
        QMessageBox.information(
            self,
            "功能开发中",
            "🤖 AI改写功能正在开发中\n\n"
            "该功能将支持：\n"
            "• 使用AI模型改写提示词\n"
            "• 优化语言表达\n"
            "• 增强细节描述\n"
            "• 调整风格倾向\n\n"
            "敬请期待！"
        )
    
    def ai_regenerate_selected(self):
        """对选中的行使用AI重新生成提示词（使用多账号池）"""
        import google.generativeai as genai
        from PIL import Image
        import io
        
        # 获取选中的行
        selected_rows = sorted(set(index.row() for index in self.prompt_table.selectedIndexes()))
        
        if not selected_rows:
            QMessageBox.warning(self, "提示", "请先选中要重新生成的行")
            return
        
        # 检查是否有原始图片
        rows_without_images = []
        valid_rows_data = []
        
        for row in selected_rows:
            if row < len(self.prompt_table_data):
                data = self.prompt_table_data[row]
                if not data.get('original_image'):
                    rows_without_images.append(data.get('group_number', f'G{row+1}'))
                else:
                    valid_rows_data.append((row, data))
        
        if rows_without_images:
            QMessageBox.warning(
                self,
                "无法生成",
                f"以下行没有原始图片，无法使用AI生成提示词：\n\n{', '.join(rows_without_images)}\n\n"
                f"请先为这些行上传原始图片。"
            )
            return
        
        # 检查多账号池是否可用
        if not ACCOUNT_POOL_AVAILABLE:
            QMessageBox.warning(
                self,
                "功能不可用",
                "多账号池功能不可用，请检查模块安装"
            )
            return
        
        # 获取账号池
        account_pool = get_account_pool()
        
        # 检查是否有可用账号
        if not account_pool.accounts:
            QMessageBox.warning(
                self,
                "缺少账号",
                "请先在视频处理设置中配置Google AI Studio账号\n\n"
                "操作步骤：\n"
                "1. 点击工具栏的 '🎬 视频处理' 按钮\n"
                "2. 在多账号标签页中添加Google AI Studio账号"
            )
            return
        
        # 检查账号池状态
        status = account_pool.get_pool_status()
        if status['active_accounts'] == 0:
            QMessageBox.warning(
                self,
                "账号不可用",
                "当前没有可用的账号\n\n"
                "所有账号都处于配额限制状态，请稍后再试"
            )
            return
        
        # 确认操作
        reply = QMessageBox.question(
            self,
            "确认重新生成",
            f"即将对选中的 {len(valid_rows_data)} 行使用AI重新生成提示词。\n\n"
            f"⚠️ 这将覆盖现有的首帧提示词和视频提示词内容。\n\n"
            f"是否继续？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        
        if reply == QMessageBox.StandardButton.No:
            return
        
        # 创建进度对话框
        progress_dialog = QDialog(self)
        progress_dialog.setWindowTitle("AI重新生成中...")
        progress_dialog.setMinimumWidth(500)
        progress_dialog.setModal(True)
        
        layout = QVBoxLayout(progress_dialog)
        
        title_label = QLabel("⚙️ 正在使用AI重新生成提示词...")
        title_label.setStyleSheet("font-size: 14px; font-weight: bold; padding: 10px;")
        layout.addWidget(title_label)
        
        current_label = QLabel("")
        current_label.setStyleSheet("color: #666; padding: 5px;")
        layout.addWidget(current_label)
        
        progress_bar = QProgressBar()
        progress_bar.setMaximum(len(valid_rows_data))
        progress_bar.setValue(0)
        layout.addWidget(progress_bar)
        
        log_text = QLabel("")
        log_text.setWordWrap(True)
        log_text.setStyleSheet("color: #888; font-size: 11px; padding: 5px;")
        layout.addWidget(log_text)
        
        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(progress_dialog.reject)
        layout.addWidget(cancel_btn)
        
        progress_dialog.show()
        QApplication.processEvents()
        
        # 配置AI模型（使用多账号池）
        try:
            # 从配置中读取模型名称（与视频处理使用相同的模型）
            model_name = self.config.get('video_ai_model', 'gemini-pro')
            # 移除 "models/" 前缀（如果有）
            if model_name.startswith('models/'):
                model_name = model_name.replace('models/', '')
            
            logging.info(f"使用AI模型: {model_name}")
            
            # 获取提示词模板（使用视频处理的模板）
            prompt_template = self.config.get('video_prompt_template', 
                '请分析这张图片，并按照以下格式生成详细的图片描述提示词：\n\n'
                '[主体]\n'
                '角色：（描述画面中的主要人物或物体）\n'
                '表情：（描述表情状态）\n'
                '动作：（详细描述正在进行的动作）\n\n'
                '[环境]\n'
                '（描述场景环境）\n\n'
                '[时间]\n'
                '（白天/夜晚等）\n\n'
                '[天气]\n'
                '（天气状况）\n\n'
                '[视角]\n'
                '（平视/仰视/俯视等）\n\n'
                '[景别]\n'
                '（全景/中景/近景/特写）\n\n'
                '请用简洁准确的语言描述，不要添加多余的修饰。'
            )
            
            success_count = 0
            fail_count = 0
            cancelled = False
            
            for idx, (row, data) in enumerate(valid_rows_data):
                if cancelled or not progress_dialog.isVisible():
                    break
                
                group_number = data.get('group_number', f'G{row+1}')
                current_label.setText(f"正在处理: {group_number} ({idx+1}/{len(valid_rows_data)})")
                log_text.setText(f"上次处理: {group_number}")
                QApplication.processEvents()
                
                try:
                    # 获取可用账号
                    account = account_pool.get_available_account()
                    if not account:
                        log_text.setText(f"❌ {group_number}: 没有可用账号")
                        fail_count += 1
                        continue
                    
                    # 使用账号
                    if not account_pool.use_account(account):
                        log_text.setText(f"❌ {group_number}: 账号 {account.name} 配额已满")
                        fail_count += 1
                        continue
                    
                    # 配置API
                    genai.configure(api_key=account.api_key)
                    model = genai.GenerativeModel(model_name)
                    
                    # 加载图片
                    image_path = Path(data['original_image'])
                    if not image_path.exists():
                        log_text.setText(f"❌ {group_number}: 图片文件不存在")
                        fail_count += 1
                        continue
                    
                    pil_image = Image.open(image_path)
                    
                    # 调用AI生成
                    try:
                        response = model.generate_content([prompt_template, pil_image])
                        result_text = response.text
                    except Exception as e:
                        error_message = str(e)
                        
                        # 检查是否是配额超限错误
                        if "ResourceExhausted" in str(type(e).__name__) or "429" in error_message:
                            # 标记账号配额超限
                            account_pool.mark_account_quota_exceeded(account)
                            log_text.setText(f"⚠️ {group_number}: 账号 {account.name} 配额超限，已自动切换")
                            fail_count += 1
                            continue
                        
                        # 检查是否是权限错误
                        elif "403" in error_message or "Forbidden" in error_message:
                            account_pool.mark_account_error(account)
                            log_text.setText(f"❌ {group_number}: 账号 {account.name} 权限错误")
                            fail_count += 1
                            continue
                        
                        # 检查是否是认证错误
                        elif "401" in error_message or "Unauthorized" in error_message:
                            account_pool.mark_account_error(account)
                            log_text.setText(f"❌ {group_number}: 账号 {account.name} 认证错误")
                            fail_count += 1
                            continue
                        
                        # 其他错误
                        else:
                            log_text.setText(f"❌ {group_number}: API调用失败 - {error_message}")
                            fail_count += 1
                            continue
                    
                    # 解析结果 - 将整个结果作为首帧提示词
                    # 因为新模板生成的是详细的结构化描述，适合作为首帧提示词
                    first_frame_prompt = result_text.strip()
                    
                    # 视频提示词留空，用户可手动填写或后续优化
                    video_prompt = ""
                    
                    # 更新数据
                    data['prompt'] = first_frame_prompt
                    data['video_prompt'] = video_prompt
                    
                    success_count += 1
                    log_text.setText(f"✅ {group_number}: 生成成功 (使用账号: {account.name})")
                    
                except Exception as e:
                    error_msg = str(e)
                    logging.error(f"生成提示词失败 ({group_number}): {error_msg}", exc_info=True)
                    
                    # 处理API错误
                    if account:
                        if "429" in error_msg or "quota" in error_msg.lower():
                            account_pool.handle_quota_error(account)
                            log_text.setText(f"❌ {group_number}: 账号 {account.name} 配额超限")
                        else:
                            account_pool.handle_api_error(account, error_msg)
                            log_text.setText(f"❌ {group_number}: API错误 - {error_msg[:50]}")
                    else:
                        log_text.setText(f"❌ {group_number}: {error_msg[:50]}")
                    
                    fail_count += 1
                
                progress_bar.setValue(idx + 1)
                QApplication.processEvents()
            
            # 刷新表格
            self.refresh_prompt_table()
            
            # 显示结果
            current_label.setText("✅ 生成完成")
            cancel_btn.setText("关闭")
            
            QMessageBox.information(
                progress_dialog,
                "生成完成",
                f"AI重新生成完成！\n\n"
                f"✅ 成功: {success_count}\n"
                f"❌ 失败: {fail_count}"
            )
            
            progress_dialog.accept()
            
        except Exception as e:
            logging.error(f"AI重新生成失败: {e}", exc_info=True)
            progress_dialog.accept()
            QMessageBox.critical(
                self,
                "错误",
                f"AI重新生成失败：\n{str(e)}"
            )
    
    def play_completion_sound(self):
        """播放任务完成提示音"""
        try:
            if winsound:
                # Windows系统：播放系统完成提示音
                winsound.PlaySound("SystemAsterisk", winsound.SND_ALIAS | winsound.SND_ASYNC)
            elif subprocess:
                # 跨平台方案
                if sys.platform.startswith('darwin'):  # macOS
                    subprocess.run(['afplay', '/System/Library/Sounds/Glass.aiff'], check=False)
                elif sys.platform.startswith('linux'):  # Linux
                    subprocess.run(['aplay', '/usr/share/sounds/alsa/Front_Right.wav'], check=False)
        except Exception as e:
            # 如果播放声音失败，忽略错误
            pass
    
    def pause_generation(self):
        """暂停生成过程"""
        if self.generation_in_progress and not self.generation_paused:
            self.generation_paused = True
            self.pause_generation_button.setEnabled(False)
            self.resume_generation_button.setEnabled(True)
            self.generate_button.setEnabled(False)
            
            # 显示暂停提示
            QMessageBox.information(
                self,
                "生成已暂停",
                "生成过程已暂停。您可以修改生成图，然后点击\"恢复生成\"继续。"
            )
            
            logging.info("生成过程已暂停")
    
    def resume_generation(self):
        """恢复生成过程"""
        if self.generation_in_progress and self.generation_paused:
            self.generation_paused = False
            self.pause_generation_button.setEnabled(True)
            self.resume_generation_button.setEnabled(False)
            self.generate_button.setEnabled(False)
            
            # 继续处理待生成的任务
            self._continue_pending_generation()
            
            logging.info("生成过程已恢复")
    
    def _continue_pending_generation(self):
        """继续处理待生成的任务"""
        if not self.pending_generation_tasks:
            # 没有待处理的任务，检查是否所有任务都完成
            self._check_generation_completion()
            return
        
        # 继续处理下一个任务
        task = self.pending_generation_tasks.pop(0)
        self._process_single_generation_task(task)
    
    def _process_single_generation_task(self, task):
        """处理单个生成任务"""
        if self.generation_paused:
            # 如果暂停了，将任务放回队列
            self.pending_generation_tasks.insert(0, task)
            return
        
        # 执行生成任务
        prompt = task['prompt']
        image_data_list = task['image_data_list']
        number = task['number']
        idx = task['idx']
        original_prompt = task['original_prompt']
        
        # 更新状态为生成中
        if 0 <= idx < len(self.prompt_table_data):
            self.prompt_table_data[idx]['status'] = '生成中'
            self.refresh_prompt_table()
        
        # 调用原有的生成逻辑
        self.run_async_worker(prompt, image_data_list, number, idx, original_prompt)
    
    def _check_generation_completion(self):
        """检查生成是否完成"""
        # 检查是否还有未完成的任务
        pending_count = sum(1 for data in self.prompt_table_data 
                          if data['status'] in ['等待中', '生成中'])
        
        if pending_count == 0:
            # 所有任务完成
            self.generation_in_progress = False
            self.generation_paused = False
            self.pause_generation_button.setEnabled(False)
            self.resume_generation_button.setEnabled(False)
            self.generate_button.setEnabled(True)
            
            # 显示完成提示
            QMessageBox.information(
                self,
                "生成完成",
                f"所有图片生成完成！\n共生成 {self.completed_images} 张图片。"
            )
            
            logging.info(f"生成完成，共生成 {self.completed_images} 张图片")

    def closeEvent(self, event):
        """窗口关闭事件"""
        self.save_config()
        event.accept()

def handle_exception(exc_type, exc_value, exc_traceback):
    """全局异常处理函数"""
    # 记录异常
    logging.error("=" * 80)
    logging.error("❌ 未捕获的异常:")
    logging.error(f"异常类型: {exc_type.__name__}")
    logging.error(f"异常信息: {exc_value}")
    logging.error("异常堆栈:", exc_info=(exc_type, exc_value, exc_traceback))
    logging.error("=" * 80)
    
    # 强制刷新日志，确保异常被记录
    for handler in logging.root.handlers:
        try:
            handler.flush()
        except:
            pass
    
    # 显示友好的错误提示
    error_msg = f"程序发生错误：\n\n{str(exc_value)}\n\n详细信息已记录到日志文件 sora_generator.log"
    try:
        from PyQt6.QtWidgets import QMessageBox
        QMessageBox.critical(None, "程序错误", error_msg)
    except:
        print(error_msg)

if __name__ == '__main__':
    try:
        # 设置全局异常处理
        sys.excepthook = handle_exception
        
        # 日志已经在模块级别配置，这里只需记录启动信息
        logging.info("=" * 60)
        logging.info("📱 应用程序主线程启动")
        logging.info(f"🐍 Python版本: {sys.version}")
        logging.info(f"📂 工作目录: {os.getcwd()}")
        logging.info(f"⏰ 启动时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        logging.info("=" * 60)
        
        # 创建应用程序
        app = QApplication(sys.argv)
        logging.info("✅ QApplication 创建成功")
        
        # 创建主窗口
        window = MainWindow()
        logging.info("✅ MainWindow 创建成功")
        
        # 显示窗口
        window.show()
        logging.info("✅ 窗口显示成功，等待用户操作...")
        
        # 运行应用程序
        logging.info("🔄 进入事件循环...")
        exit_code = app.exec()
        
        # 程序退出时强制刷新日志
        logging.info("=" * 60)
        logging.info(f"🛑 程序正常退出，退出码: {exit_code}")
        logging.info(f"⏰ 退出时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        logging.info("=" * 60)
        
        # 强制刷新所有日志处理器
        for handler in logging.root.handlers:
            handler.flush()
        
        sys.exit(exit_code)
        
    except Exception as e:
        error_msg = f"程序启动失败: {str(e)}"
        logging.error("=" * 60)
        logging.error("❌ 致命错误：程序启动失败")
        logging.error(error_msg, exc_info=True)
        logging.error("=" * 60)
        
        # 强制刷新日志
        for handler in logging.root.handlers:
            handler.flush()
        
        try:
            QMessageBox.critical(None, "启动失败", error_msg)
        except:
            print(error_msg)
        sys.exit(1) 