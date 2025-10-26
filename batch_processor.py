# -*- coding: utf-8 -*-
"""
批量任务处理器
支持自动任务拆分、多账号切换、定时执行等功能
"""

import time
import logging
from typing import List, Dict, Callable, Any, Optional, Tuple
from dataclasses import dataclass
from datetime import datetime, timedelta
import threading
from PyQt6.QtCore import QObject, pyqtSignal, QTimer
from PyQt6.QtWidgets import QApplication

from account_pool import AccountPool, AccountInfo

@dataclass
class BatchTask:
    """批处理任务"""
    task_id: str
    data: Any  # 任务数据
    priority: int = 0  # 优先级，数字越小优先级越高
    retry_count: int = 0
    max_retries: int = 3
    created_time: datetime = None
    
    def __post_init__(self):
        if self.created_time is None:
            self.created_time = datetime.now()

@dataclass
class BatchGroup:
    """批处理组"""
    group_id: str
    tasks: List[BatchTask]
    account: Optional[AccountInfo] = None
    scheduled_time: Optional[datetime] = None
    status: str = 'pending'  # pending, processing, completed, failed

class BatchProcessor(QObject):
    """批量处理器"""
    
    # 信号定义
    task_started = pyqtSignal(str)  # 任务开始
    task_completed = pyqtSignal(str, bool, str)  # 任务完成 (task_id, success, message)
    group_started = pyqtSignal(str)  # 组开始
    group_completed = pyqtSignal(str, bool, str)  # 组完成 (group_id, success, message)
    all_completed = pyqtSignal()  # 所有任务完成
    progress_updated = pyqtSignal(int, int)  # 进度更新 (completed, total)
    
    def __init__(self, account_pool: AccountPool):
        super().__init__()
        self.account_pool = account_pool
        self.batch_groups: List[BatchGroup] = []
        self.current_group_index = 0
        self.is_processing = False
        self.timer = QTimer()
        self.timer.timeout.connect(self._process_next_group)
        
        # 配置参数
        self.batch_size = 2  # 每批处理的任务数量
        self.batch_interval = 60  # 批次间隔时间（秒）
        self.task_processor: Optional[Callable] = None  # 任务处理函数
        
    def set_task_processor(self, processor_func: Callable[[Any, AccountInfo], Tuple[bool, str]]):
        """设置任务处理函数
        
        Args:
            processor_func: 处理函数，接收 (task_data, account) 参数，返回 (success, message)
        """
        self.task_processor = processor_func
    
    def add_tasks(self, tasks: List[Any], priority: int = 0) -> str:
        """添加任务到批处理器
        
        Args:
            tasks: 任务数据列表
            priority: 优先级
            
        Returns:
            batch_id: 批次ID
        """
        batch_id = f"batch_{int(time.time())}"
        
        # 将任务按批次大小分组
        for i in range(0, len(tasks), self.batch_size):
            group_id = f"{batch_id}_group_{i // self.batch_size + 1}"
            group_tasks = []
            
            for j, task_data in enumerate(tasks[i:i + self.batch_size]):
                task = BatchTask(
                    task_id=f"{group_id}_task_{j + 1}",
                    data=task_data,
                    priority=priority
                )
                group_tasks.append(task)
            
            # 计算组执行时间（考虑批次间隔）
            group_index = i // self.batch_size
            scheduled_time = datetime.now() + timedelta(seconds=group_index * self.batch_interval)
            
            batch_group = BatchGroup(
                group_id=group_id,
                tasks=group_tasks,
                scheduled_time=scheduled_time
            )
            
            self.batch_groups.append(batch_group)
            logging.info(f"添加批次组 {group_id}，包含 {len(group_tasks)} 个任务，计划执行时间: {scheduled_time}")
        
        return batch_id
    
    def start_processing(self) -> bool:
        """开始批处理"""
        if self.is_processing:
            logging.warning("批处理已在运行中")
            return False
        
        if not self.task_processor:
            logging.error("未设置任务处理函数")
            return False
        
        if not self.batch_groups:
            logging.warning("没有待处理的任务")
            return False
        
        self.is_processing = True
        self.current_group_index = 0
        
        logging.info(f"开始批处理，共 {len(self.batch_groups)} 个批次组")
        
        # 立即处理第一个批次
        self._process_next_group()
        
        return True
    
    def stop_processing(self) -> None:
        """停止批处理"""
        self.is_processing = False
        self.timer.stop()
        logging.info("批处理已停止")
    
    def _process_next_group(self) -> None:
        """处理下一个批次组"""
        if not self.is_processing or self.current_group_index >= len(self.batch_groups):
            self._finish_processing()
            return
        
        current_group = self.batch_groups[self.current_group_index]
        current_time = datetime.now()
        
        # 检查是否到了执行时间
        if current_group.scheduled_time and current_time < current_group.scheduled_time:
            # 计算等待时间
            wait_seconds = (current_group.scheduled_time - current_time).total_seconds()
            logging.info(f"批次组 {current_group.group_id} 等待 {wait_seconds:.1f} 秒后执行")
            
            # 设置定时器
            self.timer.setSingleShot(True)
            self.timer.start(int(wait_seconds * 1000))
            return
        
        # 获取可用账号
        account = self.account_pool.get_available_account()
        if not account:
            logging.warning("没有可用账号，等待30秒后重试")
            self.timer.setSingleShot(True)
            self.timer.start(30000)  # 等待30秒
            return
        
        # 开始处理当前批次
        self._process_group(current_group, account)
    
    def _process_group(self, group: BatchGroup, account: AccountInfo) -> None:
        """处理单个批次组"""
        logging.info(f"开始处理批次组 {group.group_id}，使用账号 {account.name}")
        group.status = 'processing'
        group.account = account
        
        self.group_started.emit(group.group_id)
        
        success_count = 0
        error_count = 0
        
        for task in group.tasks:
            try:
                # 检查账号是否仍然可用
                if not self.account_pool.use_account(account):
                    # 账号不可用，尝试切换到下一个账号
                    new_account = self.account_pool.get_available_account()
                    if new_account:
                        account = new_account
                        group.account = account
                        logging.info(f"切换到账号 {account.name}")
                    else:
                        logging.error("没有可用账号，跳过任务")
                        task.retry_count += 1
                        error_count += 1
                        self.task_completed.emit(task.task_id, False, "没有可用账号")
                        continue
                
                # 执行任务
                self.task_started.emit(task.task_id)
                success, message = self.task_processor(task.data, account)
                
                if success:
                    success_count += 1
                    logging.info(f"任务 {task.task_id} 完成: {message}")
                else:
                    error_count += 1
                    task.retry_count += 1
                    logging.error(f"任务 {task.task_id} 失败: {message}")
                    
                    # 如果是配额错误，处理账号状态
                    if "quota" in message.lower() or "429" in message:
                        self.account_pool.handle_quota_error(account)
                    else:
                        self.account_pool.handle_api_error(account, message)
                
                self.task_completed.emit(task.task_id, success, message)
                
                # 更新进度
                completed = self._get_completed_task_count()
                total = self._get_total_task_count()
                self.progress_updated.emit(completed, total)
                
            except Exception as e:
                error_count += 1
                task.retry_count += 1
                error_msg = f"任务执行异常: {str(e)}"
                logging.error(f"任务 {task.task_id} 异常: {error_msg}")
                self.task_completed.emit(task.task_id, False, error_msg)
        
        # 更新组状态
        if error_count == 0:
            group.status = 'completed'
            logging.info(f"批次组 {group.group_id} 完成，成功: {success_count}")
        else:
            group.status = 'failed'
            logging.warning(f"批次组 {group.group_id} 完成，成功: {success_count}, 失败: {error_count}")
        
        self.group_completed.emit(group.group_id, error_count == 0, f"成功: {success_count}, 失败: {error_count}")
        
        # 处理下一个批次
        self.current_group_index += 1
        self._process_next_group()
    
    def _finish_processing(self) -> None:
        """完成所有批处理"""
        self.is_processing = False
        self.timer.stop()
        
        # 统计结果
        total_tasks = self._get_total_task_count()
        completed_tasks = self._get_completed_task_count()
        
        logging.info(f"批处理完成，总任务: {total_tasks}, 完成: {completed_tasks}")
        self.all_completed.emit()
    
    def _get_total_task_count(self) -> int:
        """获取总任务数"""
        return sum(len(group.tasks) for group in self.batch_groups)
    
    def _get_completed_task_count(self) -> int:
        """获取已完成任务数"""
        count = 0
        for group in self.batch_groups:
            if group.status in ['completed', 'failed']:
                count += len(group.tasks)
        return count
    
    def get_processing_status(self) -> Dict:
        """获取处理状态"""
        total_tasks = self._get_total_task_count()
        completed_tasks = self._get_completed_task_count()
        
        return {
            'is_processing': self.is_processing,
            'total_groups': len(self.batch_groups),
            'current_group': self.current_group_index,
            'total_tasks': total_tasks,
            'completed_tasks': completed_tasks,
            'progress_percentage': (completed_tasks / total_tasks * 100) if total_tasks > 0 else 0,
            'groups_status': [
                {
                    'group_id': group.group_id,
                    'status': group.status,
                    'task_count': len(group.tasks),
                    'account_name': group.account.name if group.account else None,
                    'scheduled_time': group.scheduled_time.isoformat() if group.scheduled_time else None
                }
                for group in self.batch_groups
            ]
        }
    
    def clear_all_tasks(self) -> None:
        """清空所有任务"""
        self.batch_groups.clear()
        self.current_group_index = 0
        self.is_processing = False
        self.timer.stop()
        logging.info("已清空所有任务")
