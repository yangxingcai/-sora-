# -*- coding: utf-8 -*-
"""
快速测试工具函数
"""
import sys
import os
import logging
from pathlib import Path

def setup_encoding():
    """设置编码环境"""
    if sys.platform.startswith('win'):
        import codecs
        try:
            sys.stdout = codecs.getwriter('utf-8')(sys.stdout.detach())
            sys.stderr = codecs.getwriter('utf-8')(sys.stderr.detach())
        except:
            pass

def safe_print(text):
    """安全打印函数"""
    replacements = {
        '🔍': '[TEST]', '✅': '[OK]', '❌': '[ERROR]', '🎉': '[SUCCESS]',
        '⚠️': '[WARNING]', '💡': '[TIP]', '🛠️': '[FIX]', '📝': '[INFO]',
        '🖼️': '[IMAGE]', '🔧': '[TOOL]', '🚀': '[START]', '⭐': '[STAR]',
        '📊': '[DATA]', '🔒': '[LOCK]', '🔓': '[UNLOCK]', '💾': '[SAVE]',
        '📁': '[FOLDER]', '📄': '[FILE]', '🔗': '[LINK]', '⚡': '[FAST]'
    }
    
    for emoji, replacement in replacements.items():
        text = text.replace(emoji, replacement)
    
    print(text)

def quick_test(test_name, test_function):
    """快速测试函数"""
    safe_print(f"[INFO] 开始测试: {test_name}")
    try:
        result = test_function()
        if result:
            safe_print(f"[OK] {test_name} 测试通过")
        else:
            safe_print(f"[ERROR] {test_name} 测试失败")
        return result
    except Exception as e:
        safe_print(f"[ERROR] {test_name} 测试异常: {e}")
        return False

def test_module_import(module_name, class_name=None):
    """测试模块导入"""
    try:
        module = __import__(module_name)
        if class_name:
            getattr(module, class_name)
        return True
    except Exception as e:
        safe_print(f"[ERROR] 导入 {module_name} 失败: {e}")
        return False

def test_function_exists(module, function_name):
    """测试函数是否存在"""
    try:
        return hasattr(module, function_name)
    except:
        return False

def test_class_exists(module, class_name):
    """测试类是否存在"""
    try:
        return hasattr(module, class_name)
    except:
        return False

def test_method_exists(obj, method_name):
    """测试方法是否存在"""
    try:
        return hasattr(obj, method_name)
    except:
        return False

def run_batch_tests(tests):
    """批量运行测试"""
    safe_print("=" * 70)
    safe_print("开始批量测试")
    safe_print("=" * 70)
    
    passed = 0
    failed = 0
    
    for test_name, test_function in tests:
        if quick_test(test_name, test_function):
            passed += 1
        else:
            failed += 1
    
    safe_print("=" * 70)
    safe_print(f"批量测试完成 - 通过: {passed}, 失败: {failed}")
    safe_print("=" * 70)
    
    return passed, failed

