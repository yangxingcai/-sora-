#!/usr/bin/env python3
"""
场景检测问题诊断脚本
"""

import sys
sys.stdout.reconfigure(encoding='utf-8')

import logging
from pathlib import Path
from video_processor import VideoSceneDetector

# 设置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('scene_detection_debug.log', encoding='utf-8'),
        logging.StreamHandler(sys.stdout)
    ]
)

def diagnose_video(video_path: str):
    """诊断视频检测问题"""
    print("=" * 60)
    print("场景检测诊断")
    print("=" * 60)
    
    video_file = Path(video_path)
    if not video_file.exists():
        print(f"ERROR: 视频文件不存在: {video_path}")
        return
    
    print(f"视频文件: {video_file.name}")
    print()
    
    # 测试不同的参数配置
    test_configs = [
        {"threshold": 0.03, "min_scene_length": 5, "name": "极高敏感度"},
        {"threshold": 0.05, "min_scene_length": 5, "name": "高敏感度"},
        {"threshold": 0.08, "min_scene_length": 10, "name": "默认配置"},
        {"threshold": 0.15, "min_scene_length": 15, "name": "低敏感度"},
    ]
    
    for config in test_configs:
        print(f"\n【测试配置】: {config['name']}")
        print(f"  阈值: {config['threshold']}")
        print(f"  最小场景长度: {config['min_scene_length']}帧")
        print("-" * 60)
        
        try:
            detector = VideoSceneDetector(
                threshold=config['threshold'],
                min_scene_length=config['min_scene_length']
            )
            
            scenes = detector.detect_scenes(str(video_file))
            
            print(f"  检测结果: 发现 {len(scenes)} 个场景")
            
            if len(scenes) > 0:
                print(f"\n  场景详情:")
                for i, scene in enumerate(scenes[:10]):  # 显示前10个
                    print(f"    场景 {i+1}: 帧{scene.frame_number}, 时间{scene.timestamp:.2f}s")
                
                if len(scenes) > 10:
                    print(f"    ... 还有 {len(scenes) - 10} 个场景")
            
            if len(scenes) > 1:
                print(f"\n  SUCCESS: {config['name']} 可以检测到多个场景!")
                return True
                
        except Exception as e:
            print(f"  ERROR: {e}")
            import traceback
            traceback.print_exc()
    
    print("\n" + "=" * 60)
    print("诊断完成")
    print("=" * 60)
    return False

if __name__ == "__main__":
    # 测试视频
    video_path = "videos/1/videoplayback_3.mp4"
    
    if len(sys.argv) > 1:
        video_path = sys.argv[1]
    
    success = diagnose_video(video_path)
    
    if success:
        print("\nSUCCESS: 场景检测功能正常!")
    else:
        print("\nFAILED: 所有配置都无法检测到多个场景")
        print("建议: 检查视频文件是否有足够的场景变化")

