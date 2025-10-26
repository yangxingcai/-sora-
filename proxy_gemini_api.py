# -*- coding: utf-8 -*-
"""
中转API调用Gemini Pro模块
支持通过中转站API调用Google Gemini 2.5 Pro
"""

import requests
import json
import base64
import logging
from typing import Optional, Dict, Any, List
from PIL import Image
import io

class ProxyGeminiAPI:
    """中转API调用Gemini Pro的封装类"""
    
    def __init__(self, api_key: str, endpoint: str, model: str = "gemini-2.5-pro"):
        """
        初始化中转API客户端
        
        Args:
            api_key: 中转站API密钥
            endpoint: 中转站API端点地址
            model: 使用的模型名称
        """
        self.api_key = api_key
        self.endpoint = endpoint.rstrip('/')
        self.model = model
        self.session = requests.Session()
        
        # 设置请求头
        self.session.headers.update({
            'Content-Type': 'application/json',
            'Authorization': f'Bearer {api_key}',
            'User-Agent': 'Sora-Generator/1.0'
        })
        
        logging.info(f"ProxyGeminiAPI initialized: {self.endpoint}")
    
    def _encode_image(self, image: Image.Image) -> str:
        """将PIL图像编码为base64字符串"""
        try:
            # 转换为RGB模式（如果需要）
            if image.mode != 'RGB':
                image = image.convert('RGB')
            
            # 调整图像大小（Gemini API限制）
            max_size = 2048
            if max(image.size) > max_size:
                ratio = max_size / max(image.size)
                new_size = (int(image.size[0] * ratio), int(image.size[1] * ratio))
                image = image.resize(new_size, Image.Resampling.LANCZOS)
            
            # 编码为base64
            buffer = io.BytesIO()
            image.save(buffer, format='JPEG', quality=85)
            image_bytes = buffer.getvalue()
            base64_string = base64.b64encode(image_bytes).decode('utf-8')
            
            return base64_string
        except Exception as e:
            logging.error(f"图像编码失败: {e}")
            raise Exception(f"图像编码失败: {e}")
    
    def generate_content(self, prompt: str, image: Optional[Image.Image] = None, 
                        temperature: float = 0.4, max_tokens: int = 2048) -> str:
        """
        生成内容（文本或图像+文本）
        
        Args:
            prompt: 文本提示词
            image: PIL图像对象（可选）
            temperature: 生成温度
            max_tokens: 最大token数
            
        Returns:
            生成的文本内容
        """
        try:
            # 记录请求开始
            logging.info("=" * 50)
            logging.info("中转API请求开始")
            logging.info(f"端点: {self.endpoint}")
            logging.info(f"模型: {self.model}")
            logging.info(f"提示词长度: {len(prompt)} 字符")
            logging.info(f"包含图像: {'是' if image is not None else '否'}")
            logging.info(f"温度: {temperature}")
            logging.info(f"最大Token: {max_tokens}")
            
            # 构建请求数据
            request_data = {
                "model": self.model,
                "messages": [],
                "temperature": temperature,
                "max_tokens": max_tokens,
                "stream": False
            }
            
            # 构建消息内容
            content = [{"type": "text", "text": prompt}]
            
            # 如果有图像，添加图像内容
            if image is not None:
                try:
                    base64_image = self._encode_image(image)
                    content.append({
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:image/jpeg;base64,{base64_image}"
                        }
                    })
                    logging.info(f"图像编码完成，Base64长度: {len(base64_image)} 字符")
                except Exception as e:
                    logging.warning(f"图像处理失败，仅使用文本: {e}")
            
            # 添加用户消息
            request_data["messages"].append({
                "role": "user",
                "content": content
            })
            
            # 记录请求数据
            logging.info(f"请求数据大小: {len(str(request_data))} 字符")
            logging.info(f"消息数量: {len(request_data['messages'])}")
            
            # 发送请求
            # 检查端点是否已经包含/v1路径
            if self.endpoint.endswith('/v1'):
                api_url = f"{self.endpoint}/chat/completions"
            else:
                api_url = f"{self.endpoint}/v1/chat/completions"
            
            logging.info(f"发送请求到: {api_url}")
            logging.info("等待API响应...")
            
            response = self.session.post(
                api_url,
                json=request_data,
                timeout=60
            )
            
            # 记录响应状态
            logging.info(f"API响应状态: {response.status_code}")
            logging.info(f"响应头: {dict(response.headers)}")
            
            # 检查响应状态
            if response.status_code != 200:
                error_msg = f"API请求失败: {response.status_code}"
                try:
                    error_detail = response.json()
                    error_msg += f" - {error_detail.get('error', {}).get('message', 'Unknown error')}"
                    logging.error(f"API错误详情: {error_detail}")
                except:
                    error_msg += f" - {response.text}"
                    logging.error(f"API错误文本: {response.text}")
                logging.error(f"API请求失败: {error_msg}")
                raise Exception(error_msg)
            
            # 解析响应
            response_data = response.json()
            logging.info(f"响应数据大小: {len(str(response_data))} 字符")
            
            if 'choices' not in response_data or not response_data['choices']:
                logging.error(f"API返回无效响应: {response_data}")
                raise Exception("API返回无效响应：缺少choices字段")
            
            content = response_data['choices'][0].get('message', {}).get('content', '')
            logging.info(f"提取的内容长度: {len(content)} 字符")
            logging.info(f"提取的内容: {content[:200]}...")
            
            if not content:
                logging.error("API返回空内容")
                raise Exception("API返回空内容")
            
            logging.info("中转API请求成功完成")
            logging.info("=" * 50)
            return content.strip()
            
        except requests.exceptions.Timeout:
            raise Exception("API请求超时，请检查网络连接")
        except requests.exceptions.ConnectionError:
            raise Exception("无法连接到API服务器，请检查端点地址")
        except requests.exceptions.RequestException as e:
            raise Exception(f"API请求失败: {e}")
        except json.JSONDecodeError:
            raise Exception("API返回无效的JSON响应")
        except Exception as e:
            if "图像编码失败" in str(e):
                raise e
            raise Exception(f"生成内容失败: {e}")
    
    def test_connection(self) -> tuple[bool, str]:
        """测试API连接"""
        try:
            # 发送简单的测试请求
            test_prompt = "Hello, please respond with 'API connection successful'"
            response = self.generate_content(test_prompt)
            
            if response and "successful" in response.lower():
                logging.info("中转API连接测试成功")
                return True, "连接成功"
            else:
                logging.warning(f"中转API连接测试返回异常: {response}")
                return False, f"连接测试失败: {response}"
                
        except Exception as e:
            logging.error(f"中转API连接测试失败: {e}")
            return False, f"连接测试失败: {str(e)}"
    
    def get_usage_info(self) -> Dict[str, Any]:
        """获取使用信息（如果API支持）"""
        try:
            response = self.session.get(f"{self.endpoint}/v1/usage", timeout=10)
            if response.status_code == 200:
                return response.json()
            else:
                return {"error": f"无法获取使用信息: {response.status_code}"}
        except Exception as e:
            return {"error": f"获取使用信息失败: {e}"}


class ProxyGeminiManager:
    """中转API管理器"""
    
    def __init__(self):
        self.api_clients: Dict[str, ProxyGeminiAPI] = {}
        self.current_client: Optional[ProxyGeminiAPI] = None
    
    def add_api_client(self, name: str, api_key: str, endpoint: str, model: str = "gemini-2.5-pro", skip_test: bool = False) -> bool:
        """
        添加API客户端
        
        Args:
            name: 客户端名称
            api_key: API密钥
            endpoint: API端点
            model: 模型名称
            skip_test: 是否跳过连接测试（用于配置加载）
        """
        try:
            client = ProxyGeminiAPI(api_key, endpoint, model)
            
            # 如果skip_test为True，直接添加而不测试连接
            if skip_test:
                self.api_clients[name] = client
                if not self.current_client:
                    self.current_client = client
                logging.info(f"✅ 成功添加中转API客户端（跳过测试）: {name}")
                return True
            
            # 否则进行连接测试
            if client.test_connection():
                self.api_clients[name] = client
                if not self.current_client:
                    self.current_client = client
                logging.info(f"✅ 成功添加中转API客户端: {name}")
                return True
            else:
                logging.error(f"❌ 中转API客户端连接测试失败: {name}")
                return False
        except Exception as e:
            logging.error(f"❌ 添加中转API客户端失败: {e}")
            return False
    
    def remove_api_client(self, name: str) -> bool:
        """移除API客户端"""
        if name in self.api_clients:
            del self.api_clients[name]
            if self.current_client == self.api_clients.get(name):
                self.current_client = next(iter(self.api_clients.values())) if self.api_clients else None
            logging.info(f"已移除中转API客户端: {name}")
            return True
        return False
    
    def set_current_client(self, name: str) -> bool:
        """设置当前使用的API客户端"""
        if name in self.api_clients:
            self.current_client = self.api_clients[name]
            logging.info(f"已切换到中转API客户端: {name}")
            return True
        return False
    
    def get_current_client(self) -> Optional[ProxyGeminiAPI]:
        """获取当前API客户端"""
        return self.current_client
    
    def list_clients(self) -> List[str]:
        """获取所有客户端名称"""
        return list(self.api_clients.keys())
    
    def generate_content(self, prompt: str, image: Optional[Image.Image] = None, 
                        temperature: float = 0.4, max_tokens: int = 2048) -> str:
        """使用当前客户端生成内容"""
        if not self.current_client:
            raise Exception("没有可用的中转API客户端")
        
        return self.current_client.generate_content(prompt, image, temperature, max_tokens)


# 全局管理器实例
proxy_gemini_manager = ProxyGeminiManager()
