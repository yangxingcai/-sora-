# -*- coding: utf-8 -*-
"""
多账号池管理系统
支持多个Google AI Studio账号的自动切换和配额管理
"""

import time
import logging
import json
import os
from typing import List, Dict, Optional, Tuple
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta
import threading

@dataclass
class AccountInfo:
    """账号信息"""
    name: str  # 账号名称
    api_key: str  # API密钥
    is_active: bool = True  # 是否激活
    last_used: Optional[datetime] = None  # 最后使用时间
    call_count: int = 0  # 当前分钟内的调用次数
    minute_start: Optional[datetime] = None  # 当前分钟开始时间
    quota_reset_time: Optional[datetime] = None  # 配额重置时间
    error_count: int = 0  # 错误次数
    max_errors: int = 3  # 最大错误次数
    is_tested: bool = True  # 默认已检测过，可以直接使用
    
    def to_dict(self) -> Dict:
        """转换为字典，用于序列化"""
        data = asdict(self)
        # 转换datetime对象为字符串
        if data['last_used']:
            data['last_used'] = data['last_used'].isoformat()
        if data['minute_start']:
            data['minute_start'] = data['minute_start'].isoformat()
        if data['quota_reset_time']:
            data['quota_reset_time'] = data['quota_reset_time'].isoformat()
        return data
    
    @classmethod
    def from_dict(cls, data: Dict) -> 'AccountInfo':
        """从字典创建AccountInfo对象"""
        # 转换字符串为datetime对象
        if data.get('last_used'):
            data['last_used'] = datetime.fromisoformat(data['last_used'])
        if data.get('minute_start'):
            data['minute_start'] = datetime.fromisoformat(data['minute_start'])
        if data.get('quota_reset_time'):
            data['quota_reset_time'] = datetime.fromisoformat(data['quota_reset_time'])
        return cls(**data)

class AccountPool:
    """多账号池管理器"""
    
    def __init__(self, config_file: str = "account_pool.json"):
        self.accounts: List[AccountInfo] = []
        self.current_index = 0
        self.lock = threading.Lock()
        self.quota_limit = 2  # 每分钟2次调用限制
        self.quota_window = 60  # 配额窗口时间（秒）
        self.max_errors = 3  # 最大错误次数
        self.config_file = config_file
        
        # 自动加载保存的账号
        self.load_accounts()
    
    def save_accounts(self) -> bool:
        """保存账号信息到文件"""
        try:
            # 不在这里获取锁，因为调用者可能已经持有锁
            data = {
                'accounts': [account.to_dict() for account in self.accounts],
                'current_index': self.current_index,
                'last_saved': datetime.now().isoformat()
            }
            
            with open(self.config_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            
            logging.info(f"账号信息已保存到 {self.config_file}")
            return True
        except Exception as e:
            logging.error(f"保存账号信息失败: {e}")
            return False
    
    def load_accounts(self) -> bool:
        """从文件加载账号信息"""
        try:
            if not os.path.exists(self.config_file):
                logging.info(f"账号配置文件 {self.config_file} 不存在，将创建新文件")
                return True
            
            with open(self.config_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
            
            with self.lock:
                self.accounts = []
                for account_data in data.get('accounts', []):
                    try:
                        account = AccountInfo.from_dict(account_data)
                        self.accounts.append(account)
                    except Exception as e:
                        logging.error(f"加载账号失败: {e}")
                        continue
                
                self.current_index = data.get('current_index', 0)
                
                logging.info(f"成功加载 {len(self.accounts)} 个账号")
                return True
                
        except Exception as e:
            logging.error(f"加载账号信息失败: {e}")
            return False
        
    def add_account(self, name: str, api_key: str) -> bool:
        """添加账号到池中"""
        try:
            if not api_key or len(api_key.strip()) < 10:
                logging.error(f"账号 {name} 的API密钥无效")
                return False
                
            account = AccountInfo(
                name=name,
                api_key=api_key.strip(),
                is_active=True,
                is_tested=True  # 默认已检测过，可以直接使用
            )
            
            with self.lock:
                # 检查是否已存在同名账号
                for existing_account in self.accounts:
                    if existing_account.name == name:
                        logging.warning(f"账号 {name} 已存在，将更新API密钥")
                        existing_account.api_key = api_key.strip()
                        existing_account.is_active = True
                        existing_account.error_count = 0
                        existing_account.is_tested = True
                        # 保存到文件
                        self.save_accounts()
                        return True
                
                self.accounts.append(account)
                logging.info(f"成功添加账号: {name}")
                # 保存到文件
                self.save_accounts()
                return True
                
        except Exception as e:
            logging.error(f"添加账号 {name} 失败: {e}")
            return False
    
    def remove_account(self, name: str) -> bool:
        """从池中删除账号"""
        try:
            with self.lock:
                for i, account in enumerate(self.accounts):
                    if account.name == name:
                        del self.accounts[i]
                        logging.info(f"成功删除账号: {name}")
                        # 保存到文件
                        self.save_accounts()
                        return True
                
                logging.warning(f"账号 {name} 不存在")
                return False
                
        except Exception as e:
            logging.error(f"删除账号 {name} 失败: {e}")
            return False
    
    def get_available_account(self) -> Optional[AccountInfo]:
        """获取可用的账号"""
        with self.lock:
            if not self.accounts:
                logging.warning("账号池为空")
                return None
            
            # 检查所有账号的可用性
            available_accounts = []
            current_time = datetime.now()
            
            for account in self.accounts:
                if not account.is_active:
                    continue
                    
                # 检查是否在配额限制期内
                if account.quota_reset_time and current_time < account.quota_reset_time:
                    continue
                    
                # 检查当前分钟内的调用次数
                if account.minute_start:
                    time_diff = (current_time - account.minute_start).total_seconds()
                    if time_diff < self.quota_window and account.call_count >= self.quota_limit:
                        continue
                
                available_accounts.append(account)
            
            if not available_accounts:
                logging.warning("所有账号都不可用")
                return None
            
            # 选择调用次数最少的账号
            selected_account = min(available_accounts, key=lambda x: x.call_count)
            return selected_account
    
    def use_account(self, account: AccountInfo) -> bool:
        """使用账号，更新调用统计"""
        try:
            with self.lock:
                current_time = datetime.now()
                
                # 检查是否需要重置分钟计数
                if (account.minute_start is None or 
                    (current_time - account.minute_start).total_seconds() >= self.quota_window):
                    account.minute_start = current_time
                    account.call_count = 0
                
                # 检查是否超过配额限制
                if account.call_count >= self.quota_limit:
                    # 设置配额重置时间
                    account.quota_reset_time = account.minute_start + timedelta(seconds=self.quota_window)
                    logging.warning(f"账号 {account.name} 达到配额限制，将在 {account.quota_reset_time} 重置")
                    return False
                
                # 更新调用统计
                account.call_count += 1
                account.last_used = current_time
                
                logging.info(f"使用账号 {account.name}，当前分钟调用次数: {account.call_count}/{self.quota_limit}")
                return True
                
        except Exception as e:
            logging.error(f"更新账号 {account.name} 统计失败: {e}")
            return False
    
    def handle_quota_error(self, account: AccountInfo) -> None:
        """处理配额超限错误"""
        with self.lock:
            current_time = datetime.now()
            account.quota_reset_time = current_time + timedelta(seconds=self.quota_window)
            account.call_count = self.quota_limit  # 标记为已满
            logging.warning(f"账号 {account.name} 触发配额限制，将在 {account.quota_reset_time} 重置")
    
    def mark_account_quota_exceeded(self, account: AccountInfo) -> None:
        """标记账号配额超限"""
        with self.lock:
            current_time = datetime.now()
            account.quota_reset_time = current_time + timedelta(seconds=self.quota_window)
            account.call_count = self.quota_limit  # 标记为已满
            logging.warning(f"账号 {account.name} 配额超限，将在 {account.quota_reset_time} 重置")
    
    def mark_account_error(self, account: AccountInfo) -> None:
        """标记账号错误"""
        with self.lock:
            account.error_count += 1
            logging.error(f"账号 {account.name} 发生错误，错误次数: {account.error_count}")
            
            # 如果错误次数过多，暂时禁用账号
            if account.error_count >= self.max_errors:
                account.is_active = False
                logging.warning(f"账号 {account.name} 错误次数过多，已禁用")
    
    def handle_api_error(self, account: AccountInfo, error: str) -> None:
        """处理API错误"""
        with self.lock:
            account.error_count += 1
            logging.error(f"账号 {account.name} API错误: {error}，错误次数: {account.error_count}")
            
            # 如果错误次数过多，暂时禁用账号
            if account.error_count >= self.max_errors:
                account.is_active = False
                logging.warning(f"账号 {account.name} 错误次数过多，已禁用")
    
    def reset_account_errors(self, account: AccountInfo) -> None:
        """重置账号错误计数"""
        with self.lock:
            account.error_count = 0
            account.is_active = True
            logging.info(f"重置账号 {account.name} 的错误计数")
    
    def get_pool_status(self) -> Dict:
        """获取账号池状态"""
        with self.lock:
            current_time = datetime.now()
            status = {
                'total_accounts': len(self.accounts),
                'active_accounts': sum(1 for acc in self.accounts if acc.is_active),
                'accounts_detail': []
            }
            
            for account in self.accounts:
                account_info = {
                    'name': account.name,
                    'is_active': account.is_active,
                    'call_count': account.call_count,
                    'quota_limit': self.quota_limit,
                    'last_used': account.last_used.isoformat() if account.last_used else None,
                    'quota_reset_time': account.quota_reset_time.isoformat() if account.quota_reset_time else None,
                    'error_count': account.error_count,
                    'can_use_now': self._can_use_account(account, current_time)
                }
                status['accounts_detail'].append(account_info)
            
            return status
    
    def _can_use_account(self, account: AccountInfo, current_time: datetime) -> bool:
        """检查账号是否可以使用"""
        if not account.is_active:
            return False
        
        # 检查是否在配额限制期内
        if account.quota_reset_time and current_time < account.quota_reset_time:
            return False
        
        # 检查当前分钟内的调用次数
        if account.minute_start:
            time_diff = (current_time - account.minute_start).total_seconds()
            if time_diff < self.quota_window and account.call_count >= self.quota_limit:
                return False
        
        return True
    
    def clear_all_accounts(self) -> None:
        """清空所有账号"""
        with self.lock:
            self.accounts.clear()
            self.current_index = 0
            logging.info("已清空所有账号")

# 全局账号池实例
account_pool = AccountPool()

def get_account_pool() -> AccountPool:
    """获取全局账号池实例"""
    return account_pool
