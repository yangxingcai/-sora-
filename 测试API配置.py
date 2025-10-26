#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
API配置测试工具 - 用于诊断401错误
"""

import requests
import json

def test_api_with_different_configs(api_key, platform="yunwu"):
    """测试不同的API配置"""
    
    print("=" * 80)
    print(f"测试 {platform} 平台的API配置")
    print("=" * 80)
    print()
    
    # 根据平台选择URL
    if platform == "yunwu":
        base_url = "https://yunwu.ai/v1"
    elif platform == "apicore":
        base_url = "https://api.apicore.ai/v1"
    else:
        base_url = "https://vip.apiyi.com/v1"
    
    # 不同的端点和模型配置
    test_configs = [
        {
            "name": "配置1: chat/completions + sora_image",
            "endpoint": f"{base_url}/chat/completions",
            "payload": {
                "model": "sora_image",
                "messages": [
                    {"role": "system", "content": "You are a helpful assistant."},
                    {"role": "user", "content": [{"type": "text", "text": "测试"}]}
                ]
            }
        },
        {
            "name": "配置2: chat/completions + gpt-4-vision-preview",
            "endpoint": f"{base_url}/chat/completions",
            "payload": {
                "model": "gpt-4-vision-preview",
                "messages": [
                    {"role": "system", "content": "You are a helpful assistant."},
                    {"role": "user", "content": [{"type": "text", "text": "测试"}]}
                ]
            }
        },
        {
            "name": "配置3: images/generations + dall-e-3",
            "endpoint": f"{base_url}/images/generations",
            "payload": {
                "model": "dall-e-3",
                "prompt": "一只可爱的小猫",
                "n": 1,
                "size": "1024x1024"
            }
        },
        {
            "name": "配置4: chat/completions + gpt-4",
            "endpoint": f"{base_url}/chat/completions",
            "payload": {
                "model": "gpt-4",
                "messages": [
                    {"role": "user", "content": "测试"}
                ]
            }
        }
    ]
    
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}"
    }
    
    results = []
    
    for i, config in enumerate(test_configs, 1):
        print(f"\n{'='*80}")
        print(f"测试 {i}/4: {config['name']}")
        print(f"{'='*80}")
        print(f"端点: {config['endpoint']}")
        print(f"请求体: {json.dumps(config['payload'], ensure_ascii=False, indent=2)}")
        print()
        
        try:
            response = requests.post(
                config['endpoint'],
                headers=headers,
                json=config['payload'],
                timeout=10
            )
            
            print(f"状态码: {response.status_code}")
            
            if response.status_code == 200:
                print("✅ 成功！这个配置可用！")
                print(f"响应: {response.text[:200]}...")
                results.append({
                    "config": config['name'],
                    "status": "成功",
                    "code": 200
                })
            elif response.status_code == 401:
                print("❌ 401 - 认证失败")
                try:
                    error_data = response.json()
                    print(f"错误信息: {json.dumps(error_data, ensure_ascii=False, indent=2)}")
                except:
                    print(f"错误信息: {response.text}")
                results.append({
                    "config": config['name'],
                    "status": "401错误",
                    "code": 401
                })
            elif response.status_code == 404:
                print("❌ 404 - 端点不存在")
                results.append({
                    "config": config['name'],
                    "status": "端点不存在",
                    "code": 404
                })
            else:
                print(f"❌ {response.status_code} - 其他错误")
                print(f"响应: {response.text[:200]}")
                results.append({
                    "config": config['name'],
                    "status": f"错误{response.status_code}",
                    "code": response.status_code
                })
                
        except requests.exceptions.Timeout:
            print("❌ 请求超时")
            results.append({
                "config": config['name'],
                "status": "超时",
                "code": None
            })
        except Exception as e:
            print(f"❌ 异常: {e}")
            results.append({
                "config": config['name'],
                "status": f"异常: {str(e)[:50]}",
                "code": None
            })
    
    # 总结
    print("\n" + "=" * 80)
    print("测试总结")
    print("=" * 80)
    for result in results:
        status_icon = "✅" if result['status'] == "成功" else "❌"
        print(f"{status_icon} {result['config']}: {result['status']}")
    
    return results

def test_authorization_formats(api_key, platform="yunwu"):
    """测试不同的Authorization格式"""
    
    print("\n" + "=" * 80)
    print("测试不同的Authorization格式")
    print("=" * 80)
    
    if platform == "yunwu":
        url = "https://yunwu.ai/v1/chat/completions"
    elif platform == "apicore":
        url = "https://api.apicore.ai/v1/chat/completions"
    else:
        url = "https://vip.apiyi.com/v1/chat/completions"
    
    payload = {
        "model": "gpt-4",
        "messages": [{"role": "user", "content": "测试"}]
    }
    
    auth_formats = [
        ("Bearer {key}", f"Bearer {api_key}"),
        ("sk- {key}", f"sk- {api_key}"),
        ("{key}", api_key),
    ]
    
    for i, (name, auth_value) in enumerate(auth_formats, 1):
        print(f"\n测试 {i}: Authorization = {name}")
        headers = {
            "Content-Type": "application/json",
            "Authorization": auth_value
        }
        
        try:
            response = requests.post(url, headers=headers, json=payload, timeout=5)
            print(f"状态码: {response.status_code}")
            if response.status_code == 200:
                print("✅ 成功！")
                return auth_value
        except Exception as e:
            print(f"❌ 失败: {e}")
    
    return None

if __name__ == "__main__":
    print("API配置诊断工具")
    print()
    
    # 获取输入
    api_key = input("请输入API密钥: ").strip()
    platform = input("平台 (yunwu/apicore/apiyi) [yunwu]: ").strip() or "yunwu"
    
    print()
    
    # 测试不同配置
    results = test_api_with_different_configs(api_key, platform)
    
    # 如果都失败，测试Authorization格式
    if all(r['status'] != "成功" for r in results):
        print("\n所有配置都失败了，尝试测试Authorization格式...")
        test_authorization_formats(api_key, platform)
    
    print("\n" + "=" * 80)
    print("诊断完成！")
    print("=" * 80)
    print("\n建议:")
    print("1. 如果有配置成功，请记录该配置")
    print("2. 如果全部失败，可能是:")
    print("   - 密钥确实无效")
    print("   - 平台API变更")
    print("   - 需要额外的请求头")
    print("3. 联系API服务商客服确认")



