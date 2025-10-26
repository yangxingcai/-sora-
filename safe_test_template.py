# -*- coding: utf-8 -*-
"""
安全测试脚本模板 - 解决所有编码问题
使用此模板创建测试脚本，确保无编码问题
"""
import sys
import os

# 设置标准输出编码 - 解决Windows编码问题
if sys.platform.startswith('win'):
    import codecs
    sys.stdout = codecs.getwriter('utf-8')(sys.stdout.detach())
    sys.stderr = codecs.getwriter('utf-8')(sys.stderr.detach())

def safe_print(text):
    """安全打印函数 - 避免所有编码问题"""
    # 替换所有emoji为ASCII字符
    replacements = {
        '🔍': '[TEST]', '✅': '[OK]', '❌': '[ERROR]', '🎉': '[SUCCESS]',
        '⚠️': '[WARNING]', '💡': '[TIP]', '🛠️': '[FIX]', '📝': '[INFO]',
        '🖼️': '[IMAGE]', '🔧': '[TOOL]', '🚀': '[START]', '⭐': '[STAR]',
        '🎯': '[TARGET]', '💪': '[STRONG]', '🔥': '[HOT]', '✨': '[SPARKLE]'
    }
    
    for emoji, replacement in replacements.items():
        text = text.replace(emoji, replacement)
    
    print(text)

def main():
    """主函数 - 在此处添加你的测试代码"""
    safe_print("=" * 50)
    safe_print("Safe Test Script")
    safe_print("=" * 50)
    
    # 你的测试代码写在这里
    safe_print("Test completed successfully")
    
    safe_print("=" * 50)

if __name__ == "__main__":
    main()

