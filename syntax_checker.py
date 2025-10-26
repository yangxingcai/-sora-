#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
语法检查工具 - 专门用于检查Python文件语法
解决缩进、编码等语法问题

使用方法：
python syntax_checker.py [文件名]
python syntax_checker.py  # 检查所有Python文件
"""

import sys
import os
import ast
import codecs
from pathlib import Path

def setup_encoding():
    """设置编码环境"""
    if sys.platform.startswith('win'):
        try:
            sys.stdout = codecs.getwriter('utf-8')(sys.stdout.detach())
            sys.stderr = codecs.getwriter('utf-8')(sys.stderr.detach())
        except:
            pass

def safe_print(message):
    """安全打印函数"""
    message = str(message).encode('ascii', 'replace').decode('ascii')
    print(message)

def check_syntax(file_path):
    """
    检查单个Python文件的语法
    
    Args:
        file_path: 文件路径
        
    Returns:
        tuple: (是否成功, 错误信息)
    """
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            content = f.read()
        
        # 使用ast.parse检查语法
        ast.parse(content)
        return True, None
        
    except SyntaxError as e:
        error_msg = f"语法错误: {e.msg}\n文件: {file_path}\n行号: {e.lineno}\n位置: {e.offset}"
        return False, error_msg
        
    except IndentationError as e:
        error_msg = f"缩进错误: {e.msg}\n文件: {file_path}\n行号: {e.lineno}\n位置: {e.offset}"
        return False, error_msg
        
    except Exception as e:
        error_msg = f"检查失败: {e}\n文件: {file_path}"
        return False, error_msg

def check_all_python_files():
    """检查当前目录下所有Python文件"""
    python_files = [
        'main.py',
        'video_dialog.py', 
        'video_processor.py',
        'account_pool.py',
        'proxy_gemini_api.py',
        'proxy_gemini_dialog.py'
    ]
    
    results = {}
    
    for file_name in python_files:
        if os.path.exists(file_name):
            success, error = check_syntax(file_name)
            results[file_name] = (success, error)
        else:
            results[file_name] = (False, f"文件不存在: {file_name}")
    
    return results

def main():
    """主函数"""
    setup_encoding()
    
    safe_print("=" * 60)
    safe_print("Python语法检查工具")
    safe_print("=" * 60)
    
    if len(sys.argv) > 1:
        # 检查指定文件
        file_path = sys.argv[1]
        if os.path.exists(file_path):
            safe_print(f"检查文件: {file_path}")
            success, error = check_syntax(file_path)
            if success:
                safe_print("[OK] 语法检查通过")
            else:
                safe_print(f"[ERROR] {error}")
        else:
            safe_print(f"[ERROR] 文件不存在: {file_path}")
    else:
        # 检查所有Python文件
        safe_print("检查所有Python文件...")
        results = check_all_python_files()
        
        success_count = 0
        total_count = len(results)
        
        for file_name, (success, error) in results.items():
            if success:
                safe_print(f"[OK] {file_name} - 语法正确")
                success_count += 1
            else:
                safe_print(f"[ERROR] {file_name} - {error}")
        
        safe_print("=" * 60)
        safe_print(f"检查完成: {success_count}/{total_count} 个文件通过")
        
        if success_count == total_count:
            safe_print("[SUCCESS] 所有文件语法正确")
        else:
            safe_print("[WARNING] 部分文件存在语法错误")
        
        safe_print("=" * 60)

if __name__ == "__main__":
    main()

