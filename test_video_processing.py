#!/usr/bin/env python3
"""
视频处理功能测试脚本
用于验证场景检测和预览功能的修复效果
"""

import sys
import logging
from pathlib import Path
from video_processor import VideoSceneDetector, get_video_info

def test_video_processing(video_path: str):
    """测试视频处理功能"""
    print("🎬 视频处理功能测试")
    print("=" * 50)
    
    # 检查视频文件
    video_file = Path(video_path)
    if not video_file.exists():
        print(f"❌ 视频文件不存在: {video_path}")
        return False
    
    print(f"📁 视频文件: {video_file.name}")
    
    # 获取视频信息
    print("\n📊 获取视频信息...")
    info = get_video_info(str(video_file))
    if info:
        print(f"   分辨率: {info['width']}x{info['height']}")
        print(f"   FPS: {info['fps']:.2f}")
        print(f"   总帧数: {info['frame_count']}")
        print(f"   时长: {info['duration']:.2f}秒")
    else:
        print("❌ 无法获取视频信息")
        return False
    
    # 测试不同的检测参数
    test_configs = [
        {"threshold": 0.05, "min_scene_length": 5, "name": "高敏感度"},
        {"threshold": 0.08, "min_scene_length": 10, "name": "默认设置"},
        {"threshold": 0.15, "min_scene_length": 15, "name": "低敏感度"},
        {"threshold": 0.3, "min_scene_length": 20, "name": "极低敏感度"},
    ]
    
    for config in test_configs:
        print(f"\n🔍 测试配置: {config['name']}")
        print(f"   阈值: {config['threshold']}, 最小场景长度: {config['min_scene_length']}帧")
        
        try:
            detector = VideoSceneDetector(
                threshold=config['threshold'],
                min_scene_length=config['min_scene_length']
            )
            
            def progress_callback(current, total, message):
                if current % 100 == 0 or "检测到场景" in message:
                    progress = int((current / total) * 100) if total > 0 else 0
                    print(f"   进度: {progress}% - {message}")
            
            scenes = detector.detect_scenes(str(video_file), progress_callback)
            
            print(f"   ✅ 检测到 {len(scenes)} 个场景")
            
            if len(scenes) > 1:
                print("   📋 场景详情:")
                for i, scene in enumerate(scenes[:5]):  # 只显示前5个
                    print(f"      场景 {i+1}: 帧{scene.frame_number}, 时间{scene.timestamp:.2f}s")
                if len(scenes) > 5:
                    print(f"      ... 还有 {len(scenes) - 5} 个场景")
            
            # 如果检测到多个场景，认为测试成功
            if len(scenes) > 1:
                print(f"   🎉 成功！{config['name']} 配置可以检测到多个场景")
                return True
            else:
                print(f"   ⚠️  {config['name']} 配置只检测到1个场景")
                
        except Exception as e:
            print(f"   ❌ 测试失败: {e}")
    
    print("\n❌ 所有配置都无法检测到多个场景")
    return False

def main():
    """主函数"""
    # 设置日志
    logging.basicConfig(level=logging.INFO, format='%(levelname)s: %(message)s')
    
    # 检查命令行参数
    if len(sys.argv) != 2:
        print("使用方法: python test_video_processing.py <视频文件路径>")
        print("示例: python test_video_processing.py videos/1/videoplayback_3.mp4")
        return
    
    video_path = sys.argv[1]
    
    # 运行测试
    success = test_video_processing(video_path)
    
    if success:
        print("\n🎉 测试通过！视频处理功能已修复")
        print("\n💡 建议:")
        print("   1. 在视频处理对话框中调整检测参数")
        print("   2. 如果检测不到场景，降低检测灵敏度")
        print("   3. 如果场景太多，提高检测灵敏度")
    else:
        print("\n❌ 测试失败！请检查视频文件或调整参数")

if __name__ == "__main__":
    main()
