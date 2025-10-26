# -*- coding: utf-8 -*-
"""
智能API调用管理器
支持多账号轮询、配额管理、智能重试等功能
"""

import time
import logging
import asyncio
import aiohttp
from typing import Optional, Tuple, Dict, Any
from datetime import datetime, timedelta
import threading
from PyQt6.QtCore import QObject, pyqtSignal, QTimer
from PyQt6.QtWidgets import QApplication

from account_pool import AccountPool, AccountInfo

class APIError(Exception):
    """API调用异常"""
    def __init__(self, message: str, error_code: str = None, retry_after: int = None):
        super().__init__(message)
        self.error_code = error_code
        self.retry_after = retry_after

class APICallManager(QObject):
    """智能API调用管理器"""
    
    # 信号定义
    quota_exceeded = pyqtSignal(str, int)  # 配额超限 (account_name, retry_after_seconds)
    account_switched = pyqtSignal(str, str)  # 账号切换 (from_account, to_account)
    retry_scheduled = pyqtSignal(str, int)  # 重试安排 (task_id, retry_after_seconds)
    all_accounts_exhausted = pyqtSignal()  # 所有账号耗尽
    
    def __init__(self, account_pool: AccountPool):
        super().__init__()
        self.account_pool = account_pool
        self.current_account_index = 0
        self.retry_tasks = {}  # 重试任务队列
        self.lock = threading.Lock()
        
        # 配置参数
        self.max_retries = 3
        self.retry_delay_base = 60  # 基础重试延迟（秒）
        self.quota_reset_buffer = 300  # 配额重置缓冲时间（秒）
        
        # 启动重试任务检查器
        self.retry_timer = QTimer()
        self.retry_timer.timeout.connect(self._check_retry_tasks)
        self.retry_timer.start(10000)  # 每10秒检查一次
        
        logging.info("API调用管理器初始化完成")
    
    def get_next_available_account(self) -> Optional[AccountInfo]:
        """获取下一个可用账号"""
        with self.lock:
            available_accounts = []
            
            for account in self.account_pool.accounts:
                if not account.is_active:
                    continue
                    
                # 检查错误次数
                if account.error_count >= account.max_errors:
                    continue
                
                # 检查配额重置时间
                if account.quota_reset_time and datetime.now() < account.quota_reset_time:
                    continue
                
                # 检查当前分钟内的调用次数
                now = datetime.now()
                if account.minute_start and (now - account.minute_start).seconds < 60:
                    if account.call_count >= 2:  # 免费账号每分钟限制2次
                        continue
                else:
                    # 重置分钟计数
                    account.minute_start = now
                    account.call_count = 0
                
                available_accounts.append(account)
            
            if not available_accounts:
                logging.warning("没有可用的账号")
                self.all_accounts_exhausted.emit()
                return None
            
            # 选择账号（轮询策略）
            if self.current_account_index >= len(available_accounts):
                self.current_account_index = 0
            
            selected_account = available_accounts[self.current_account_index]
            self.current_account_index = (self.current_account_index + 1) % len(available_accounts)
            
            logging.info(f"选择账号: {selected_account.name}")
            return selected_account
    
    def update_account_usage(self, account: AccountInfo, success: bool = True):
        """更新账号使用情况"""
        with self.lock:
            now = datetime.now()
            account.last_used = now
            
            if success:
                account.call_count += 1
                account.error_count = 0  # 重置错误计数
                logging.info(f"账号 {account.name} 调用成功，当前分钟调用次数: {account.call_count}")
            else:
                account.error_count += 1
                logging.warning(f"账号 {account.name} 调用失败，错误次数: {account.error_count}")
                
                # 如果错误次数过多，暂时禁用账号
                if account.error_count >= account.max_errors:
                    account.is_active = False
                    logging.warning(f"账号 {account.name} 错误次数过多，已暂时禁用")
    
    def handle_quota_exceeded(self, account: AccountInfo, retry_after: int = None):
        """处理配额超限"""
        with self.lock:
            now = datetime.now()
            
            if retry_after:
                # 使用API返回的重试时间
                account.quota_reset_time = now + timedelta(seconds=retry_after)
                logging.warning(f"账号 {account.name} 配额超限，{retry_after}秒后重试")
            else:
                # 使用默认的24小时重置时间
                account.quota_reset_time = now + timedelta(hours=24)
                logging.warning(f"账号 {account.name} 配额超限，24小时后重试")
            
            # 暂时禁用账号
            account.is_active = False
            
            # 发出信号
            self.quota_exceeded.emit(account.name, retry_after or 86400)
    
    def schedule_retry(self, task_id: str, retry_after: int):
        """安排重试任务"""
        retry_time = datetime.now() + timedelta(seconds=retry_after)
        self.retry_tasks[task_id] = retry_time
        logging.info(f"任务 {task_id} 将在 {retry_after} 秒后重试")
        self.retry_scheduled.emit(task_id, retry_after)
    
    def _check_retry_tasks(self):
        """检查重试任务"""
        now = datetime.now()
        ready_tasks = []
        
        for task_id, retry_time in list(self.retry_tasks.items()):
            if now >= retry_time:
                ready_tasks.append(task_id)
                del self.retry_tasks[task_id]
        
        if ready_tasks:
            logging.info(f"有 {len(ready_tasks)} 个任务可以重试")
    
    def reset_account_quota(self, account: AccountInfo):
        """重置账号配额"""
        with self.lock:
            account.quota_reset_time = None
            account.is_active = True
            account.error_count = 0
            account.call_count = 0
            account.minute_start = None
            logging.info(f"账号 {account.name} 配额已重置")
    
    def get_account_status(self) -> Dict[str, Any]:
        """获取账号状态信息"""
        with self.lock:
            status = {
                'total_accounts': len(self.account_pool.accounts),
                'active_accounts': 0,
                'quota_exceeded_accounts': 0,
                'error_disabled_accounts': 0,
                'account_details': []
            }
            
            for account in self.account_pool.accounts:
                account_info = {
                    'name': account.name,
                    'is_active': account.is_active,
                    'call_count': account.call_count,
                    'error_count': account.error_count,
                    'quota_reset_time': account.quota_reset_time,
                    'last_used': account.last_used
                }
                
                if account.is_active:
                    if account.quota_reset_time and datetime.now() < account.quota_reset_time:
                        status['quota_exceeded_accounts'] += 1
                    else:
                        status['active_accounts'] += 1
                else:
                    if account.error_count >= account.max_errors:
                        status['error_disabled_accounts'] += 1
                
                status['account_details'].append(account_info)
            
            return status

class SmartAPICaller:
    """智能API调用器"""
    
    def __init__(self, call_manager: APICallManager):
        self.call_manager = call_manager
        self.logger = logging.getLogger(__name__)
    
    async def call_with_retry(self, call_func, *args, **kwargs) -> Tuple[bool, str, Optional[AccountInfo]]:
        """
        带重试机制的API调用
        
        Args:
            call_func: 调用函数
            *args, **kwargs: 调用参数
            
        Returns:
            (success, message, account_used)
        """
        last_error = None
        used_accounts = set()
        
        for attempt in range(self.call_manager.max_retries + 1):
            # 获取可用账号
            account = self.call_manager.get_next_available_account()
            if not account:
                if attempt == 0:
                    return False, "没有可用的账号", None
                else:
                    # 等待一段时间后重试
                    await asyncio.sleep(30)
                    continue
            
            # 避免重复使用同一个账号
            if account.name in used_accounts:
                if len(used_accounts) >= len(self.call_manager.account_pool.accounts):
                    return False, "所有账号都已尝试过", None
                continue
            
            used_accounts.add(account.name)
            
            try:
                self.logger.info(f"尝试使用账号 {account.name} 进行API调用 (第{attempt + 1}次尝试)")
                
                # 执行API调用
                result = await call_func(account, *args, **kwargs)
                
                # 更新账号使用情况
                self.call_manager.update_account_usage(account, success=True)
                
                self.logger.info(f"账号 {account.name} API调用成功")
                return True, "调用成功", account
                
            except APIError as e:
                self.logger.warning(f"账号 {account.name} API调用失败: {e}")
                last_error = e
                
                # 更新账号使用情况
                self.call_manager.update_account_usage(account, success=False)
                
                # 处理特定错误
                if e.error_code == '429':  # 配额超限
                    retry_after = e.retry_after or 3600  # 默认1小时
                    self.call_manager.handle_quota_exceeded(account, retry_after)
                    
                    if e.retry_after:
                        self.logger.info(f"账号 {account.name} 配额超限，{e.retry_after}秒后重试")
                    else:
                        self.logger.info(f"账号 {account.name} 配额超限，24小时后重试")
                
                elif e.error_code == '403':  # 权限错误
                    self.logger.error(f"账号 {account.name} 权限错误，暂时禁用")
                    account.is_active = False
                
                elif e.error_code == '401':  # 认证错误
                    self.logger.error(f"账号 {account.name} 认证错误，暂时禁用")
                    account.is_active = False
                
                # 如果不是最后一次尝试，等待后重试
                if attempt < self.call_manager.max_retries:
                    wait_time = min(30 * (2 ** attempt), 300)  # 指数退避，最大5分钟
                    self.logger.info(f"等待 {wait_time} 秒后重试...")
                    await asyncio.sleep(wait_time)
                
            except Exception as e:
                self.logger.error(f"账号 {account.name} 调用异常: {e}", exc_info=True)
                last_error = e
                self.call_manager.update_account_usage(account, success=False)
                
                if attempt < self.call_manager.max_retries:
                    await asyncio.sleep(30)
        
        # 所有重试都失败了
        error_msg = str(last_error) if last_error else "未知错误"
        return False, f"所有重试都失败: {error_msg}", None

# 全局实例
_api_call_manager = None

def get_api_call_manager(account_pool: AccountPool = None) -> APICallManager:
    """获取API调用管理器单例"""
    global _api_call_manager
    if _api_call_manager is None and account_pool:
        _api_call_manager = APICallManager(account_pool)
    return _api_call_manager

