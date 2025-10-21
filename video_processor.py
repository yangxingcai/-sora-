"""
视频处理模块 - 场景检测和帧提取
用于从视频中自动检测场景变化并提取关键帧
"""

import cv2
import numpy as np
import logging
from pathlib import Path
from typing import List, Tuple, Optional
from dataclasses import dataclass

@dataclass
class SceneFrame:
    """场景帧数据类"""
    frame_number: int  # 帧号
    timestamp: float   # 时间戳（秒）
    frame: np.ndarray  # 图像数据
    scene_index: int   # 场景索引
    
    def get_thumbnail(self, size: Tuple[int, int] = (320, 180)) -> np.ndarray:
        """获取缩略图"""
        return cv2.resize(self.frame, size, interpolation=cv2.INTER_AREA)


class VideoSceneDetector:
    """视频场景检测器"""
    
    def __init__(self, threshold: float = 0.15, min_scene_length: int = 15):
        """
        初始化场景检测器
        
        Args:
            threshold: 场景变化阈值（0-1范围，越小越敏感，建议范围: 0.1-0.3）
            min_scene_length: 最小场景长度（帧数），避免检测到过短的场景
        """
        self.threshold = threshold
        self.min_scene_length = min_scene_length
        self.logger = logging.getLogger(__name__)
        
    def detect_scenes(self, video_path: str, progress_callback=None) -> List[SceneFrame]:
        """
        检测视频中的场景并提取首帧
        
        Args:
            video_path: 视频文件路径
            progress_callback: 进度回调函数 callback(current, total, message)
            
        Returns:
            场景帧列表
        """
        video_path = Path(video_path)
        if not video_path.exists():
            raise FileNotFoundError(f"视频文件不存在: {video_path}")
        
        self.logger.info(f"开始处理视频: {video_path.name}")
        
        # 打开视频
        cap = cv2.VideoCapture(str(video_path))
        if not cap.isOpened():
            raise ValueError(f"无法打开视频文件: {video_path}")
        
        try:
            # 获取视频信息
            fps = cap.get(cv2.CAP_PROP_FPS)
            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            
            self.logger.info(f"视频信息 - FPS: {fps}, 总帧数: {total_frames}")
            
            scene_frames = []
            prev_frame = None
            frame_count = 0
            scene_index = 0
            last_scene_frame = -self.min_scene_length  # 上一个场景的帧号
            
            while True:
                ret, frame = cap.read()
                if not ret:
                    break
                
                frame_count += 1
                
                # 更新进度
                if progress_callback and frame_count % 30 == 0:
                    progress = int((frame_count / total_frames) * 100)
                    progress_callback(frame_count, total_frames, 
                                     f"正在分析场景... {progress}%")
                
                # 将帧转换为灰度图进行比较
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                
                if prev_frame is None:
                    # 第一帧总是作为场景
                    scene_frame = SceneFrame(
                        frame_number=frame_count,
                        timestamp=frame_count / fps,
                        frame=frame.copy(),
                        scene_index=scene_index
                    )
                    scene_frames.append(scene_frame)
                    last_scene_frame = frame_count
                    scene_index += 1
                    self.logger.info(f"检测到场景 {scene_index}: 帧{frame_count}")
                else:
                    # 检查场景是否足够长
                    if frame_count - last_scene_frame < self.min_scene_length:
                        prev_frame = gray
                        continue
                    
                    # 计算帧差异（归一化到0-1范围）
                    diff = cv2.absdiff(prev_frame, gray)
                    mean_diff = np.mean(diff) / 255.0  # 归一化
                    
                    # 如果差异超过阈值，认为是新场景
                    if mean_diff > self.threshold:
                        scene_frame = SceneFrame(
                            frame_number=frame_count,
                            timestamp=frame_count / fps,
                            frame=frame.copy(),
                            scene_index=scene_index
                        )
                        scene_frames.append(scene_frame)
                        last_scene_frame = frame_count
                        scene_index += 1
                        self.logger.info(f"检测到场景 {scene_index}: 帧{frame_count}, 差异值: {mean_diff:.2f}")
                
                prev_frame = gray
            
            self.logger.info(f"场景检测完成，共检测到 {len(scene_frames)} 个场景")
            
            if progress_callback:
                progress_callback(total_frames, total_frames, 
                                 f"完成！共检测到 {len(scene_frames)} 个场景")
            
            return scene_frames
            
        finally:
            cap.release()
    
    def extract_frames_at_intervals(self, video_path: str, interval_seconds: float = 2.0,
                                   progress_callback=None) -> List[SceneFrame]:
        """
        按时间间隔提取帧（备用方法，如果场景检测效果不好可使用）
        
        Args:
            video_path: 视频文件路径
            interval_seconds: 提取间隔（秒）
            progress_callback: 进度回调函数
            
        Returns:
            帧列表
        """
        video_path = Path(video_path)
        if not video_path.exists():
            raise FileNotFoundError(f"视频文件不存在: {video_path}")
        
        cap = cv2.VideoCapture(str(video_path))
        if not cap.isOpened():
            raise ValueError(f"无法打开视频文件: {video_path}")
        
        try:
            fps = cap.get(cv2.CAP_PROP_FPS)
            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            interval_frames = int(fps * interval_seconds)
            
            frames = []
            frame_count = 0
            scene_index = 0
            
            while True:
                ret, frame = cap.read()
                if not ret:
                    break
                
                frame_count += 1
                
                if frame_count % interval_frames == 1:  # 每个间隔的第一帧
                    scene_frame = SceneFrame(
                        frame_number=frame_count,
                        timestamp=frame_count / fps,
                        frame=frame.copy(),
                        scene_index=scene_index
                    )
                    frames.append(scene_frame)
                    scene_index += 1
                    
                    if progress_callback:
                        progress = int((frame_count / total_frames) * 100)
                        progress_callback(frame_count, total_frames, 
                                         f"正在提取帧... {progress}%")
            
            return frames
            
        finally:
            cap.release()


def save_frame_to_file(frame: np.ndarray, output_path: str) -> bool:
    """
    保存帧到文件
    
    Args:
        frame: 图像数据
        output_path: 输出文件路径
        
    Returns:
        是否成功
    """
    try:
        cv2.imwrite(output_path, frame)
        return True
    except Exception as e:
        logging.error(f"保存帧失败: {e}")
        return False


def get_video_info(video_path: str) -> Optional[dict]:
    """
    获取视频基本信息
    
    Args:
        video_path: 视频文件路径
        
    Returns:
        视频信息字典，包含: width, height, fps, frame_count, duration
    """
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        return None
    
    try:
        info = {
            'width': int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
            'height': int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)),
            'fps': cap.get(cv2.CAP_PROP_FPS),
            'frame_count': int(cap.get(cv2.CAP_PROP_FRAME_COUNT)),
        }
        info['duration'] = info['frame_count'] / info['fps'] if info['fps'] > 0 else 0
        return info
    finally:
        cap.release()


if __name__ == "__main__":
    # 测试代码
    logging.basicConfig(level=logging.INFO)
    
    # 示例使用
    detector = VideoSceneDetector(threshold=30.0, min_scene_length=15)
    
    # 这里需要替换为实际的视频路径进行测试
    # scenes = detector.detect_scenes("test_video.mp4")
    # for i, scene in enumerate(scenes):
    #     print(f"场景 {i+1}: 帧号{scene.frame_number}, 时间{scene.timestamp:.2f}秒")

