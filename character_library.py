"""
角色库管理模块
提供角色数据的CRUD操作和持久化存储
"""

import json
import logging
from pathlib import Path
from typing import List, Dict, Optional
from datetime import datetime


class Character:
    """角色数据类"""
    
    def __init__(self, name: str, image_paths: List[str] = None, 
                 aliases: List[str] = None, tags: List[str] = None,
                 usage_count: int = 0, created_at: str = None, updated_at: str = None):
        """
        初始化角色
        
        Args:
            name: 角色名称（必填）
            image_paths: 角色参考图路径列表
            aliases: 别名列表（用于匹配）
            tags: 标签列表（用于分类）
            usage_count: 使用次数
            created_at: 创建时间
            updated_at: 更新时间
        """
        self.name = name
        self.image_paths = image_paths or []
        self.aliases = aliases or []
        self.tags = tags or []
        self.usage_count = usage_count
        self.created_at = created_at or datetime.now().isoformat()
        self.updated_at = updated_at or datetime.now().isoformat()
    
    def to_dict(self) -> Dict:
        """转换为字典"""
        return {
            'name': self.name,
            'image_paths': self.image_paths,
            'aliases': self.aliases,
            'tags': self.tags,
            'usage_count': self.usage_count,
            'created_at': self.created_at,
            'updated_at': self.updated_at
        }
    
    @classmethod
    def from_dict(cls, data: Dict) -> 'Character':
        """从字典创建角色"""
        return cls(
            name=data.get('name', ''),
            image_paths=data.get('image_paths', []),
            aliases=data.get('aliases', []),
            tags=data.get('tags', []),
            usage_count=data.get('usage_count', 0),
            created_at=data.get('created_at'),
            updated_at=data.get('updated_at')
        )
    
    def update_timestamp(self):
        """更新时间戳"""
        self.updated_at = datetime.now().isoformat()
    
    def increment_usage(self):
        """增加使用次数"""
        self.usage_count += 1
        self.update_timestamp()
    
    def add_image(self, image_path: str):
        """添加参考图"""
        if image_path not in self.image_paths:
            self.image_paths.append(image_path)
            self.update_timestamp()
    
    def remove_image(self, image_path: str):
        """删除参考图"""
        if image_path in self.image_paths:
            self.image_paths.remove(image_path)
            self.update_timestamp()
    
    def add_alias(self, alias: str):
        """添加别名"""
        if alias and alias not in self.aliases:
            self.aliases.append(alias)
            self.update_timestamp()
    
    def remove_alias(self, alias: str):
        """删除别名"""
        if alias in self.aliases:
            self.aliases.remove(alias)
            self.update_timestamp()
    
    def add_tag(self, tag: str):
        """添加标签"""
        if tag and tag not in self.tags:
            self.tags.append(tag)
            self.update_timestamp()
    
    def remove_tag(self, tag: str):
        """删除标签"""
        if tag in self.tags:
            self.tags.remove(tag)
            self.update_timestamp()
    
    def matches_name(self, query: str) -> bool:
        """检查名称或别名是否匹配查询"""
        query_lower = query.lower()
        if query_lower in self.name.lower():
            return True
        for alias in self.aliases:
            if query_lower in alias.lower():
                return True
        return False


class CharacterLibrary:
    """角色库管理类"""
    
    def __init__(self, library_file: str = "character_library.json"):
        """
        初始化角色库
        
        Args:
            library_file: 角色库JSON文件路径
        """
        self.library_file = Path(library_file)
        self.characters: Dict[str, Character] = {}
        self.load()
    
    def load(self):
        """从文件加载角色库"""
        try:
            if self.library_file.exists():
                with open(self.library_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    
                    self.characters = {}
                    for char_data in data.get('characters', []):
                        char = Character.from_dict(char_data)
                        self.characters[char.name] = char
                    
                    logging.info(f"角色库已加载: {len(self.characters)} 个角色")
            else:
                logging.info("角色库文件不存在，将创建新文件")
                self.characters = {}
        except Exception as e:
            logging.error(f"加载角色库失败: {e}", exc_info=True)
            self.characters = {}
    
    def save(self):
        """保存角色库到文件"""
        try:
            data = {
                'version': '1.0',
                'updated_at': datetime.now().isoformat(),
                'characters': [char.to_dict() for char in self.characters.values()]
            }
            
            with open(self.library_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            
            logging.info(f"角色库已保存: {len(self.characters)} 个角色")
            return True
        except Exception as e:
            logging.error(f"保存角色库失败: {e}", exc_info=True)
            return False
    
    def add_character(self, character: Character) -> bool:
        """添加角色"""
        if not character.name:
            logging.warning("角色名称不能为空")
            return False
        
        if character.name in self.characters:
            logging.warning(f"角色已存在: {character.name}")
            return False
        
        self.characters[character.name] = character
        self.save()
        logging.info(f"角色已添加: {character.name}")
        return True
    
    def update_character(self, name: str, character: Character) -> bool:
        """更新角色"""
        if name not in self.characters:
            logging.warning(f"角色不存在: {name}")
            return False
        
        # 如果名称改变，需要删除旧的并添加新的
        if name != character.name:
            if character.name in self.characters:
                logging.warning(f"新角色名已存在: {character.name}")
                return False
            del self.characters[name]
        
        character.update_timestamp()
        self.characters[character.name] = character
        self.save()
        logging.info(f"角色已更新: {character.name}")
        return True
    
    def delete_character(self, name: str) -> bool:
        """删除角色"""
        if name not in self.characters:
            logging.warning(f"角色不存在: {name}")
            return False
        
        del self.characters[name]
        self.save()
        logging.info(f"角色已删除: {name}")
        return True
    
    def get_character(self, name: str) -> Optional[Character]:
        """获取角色"""
        return self.characters.get(name)
    
    def get_all_characters(self) -> List[Character]:
        """获取所有角色"""
        return list(self.characters.values())
    
    def search_characters(self, query: str) -> List[Character]:
        """搜索角色"""
        if not query:
            return self.get_all_characters()
        
        results = []
        for char in self.characters.values():
            if char.matches_name(query):
                results.append(char)
        
        return results
    
    def get_characters_by_tag(self, tag: str) -> List[Character]:
        """按标签获取角色"""
        results = []
        for char in self.characters.values():
            if tag in char.tags:
                results.append(char)
        return results
    
    def get_character_by_alias(self, alias: str) -> Optional[Character]:
        """通过别名获取角色"""
        alias_lower = alias.lower()
        for char in self.characters.values():
            if alias_lower == char.name.lower():
                return char
            for char_alias in char.aliases:
                if alias_lower == char_alias.lower():
                    return char
        return None
    
    def increment_character_usage(self, name: str):
        """增加角色使用次数"""
        char = self.get_character(name)
        if char:
            char.increment_usage()
            self.save()
    
    def get_statistics(self) -> Dict:
        """获取统计信息"""
        total_chars = len(self.characters)
        total_images = sum(len(char.image_paths) for char in self.characters.values())
        total_usage = sum(char.usage_count for char in self.characters.values())
        
        # 最常用角色
        most_used = sorted(
            self.characters.values(),
            key=lambda c: c.usage_count,
            reverse=True
        )[:10]
        
        # 最新添加
        recently_added = sorted(
            self.characters.values(),
            key=lambda c: c.created_at,
            reverse=True
        )[:10]
        
        return {
            'total_characters': total_chars,
            'total_images': total_images,
            'total_usage': total_usage,
            'most_used': most_used,
            'recently_added': recently_added
        }
    
    def export_to_csv(self, file_path: str) -> bool:
        """导出到CSV"""
        try:
            import csv
            
            with open(file_path, 'w', newline='', encoding='utf-8') as f:
                writer = csv.writer(f)
                writer.writerow(['名称', '图片数量', '别名', '标签', '使用次数', '创建时间'])
                
                for char in self.characters.values():
                    writer.writerow([
                        char.name,
                        len(char.image_paths),
                        ', '.join(char.aliases),
                        ', '.join(char.tags),
                        char.usage_count,
                        char.created_at
                    ])
            
            logging.info(f"角色库已导出到: {file_path}")
            return True
        except Exception as e:
            logging.error(f"导出失败: {e}", exc_info=True)
            return False
    
    def import_from_csv(self, file_path: str) -> bool:
        """从CSV导入"""
        try:
            import csv
            
            with open(file_path, 'r', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                imported_count = 0
                
                for row in reader:
                    name = row.get('名称', '').strip()
                    if not name or name in self.characters:
                        continue
                    
                    aliases = [a.strip() for a in row.get('别名', '').split(',') if a.strip()]
                    tags = [t.strip() for t in row.get('标签', '').split(',') if t.strip()]
                    
                    char = Character(
                        name=name,
                        aliases=aliases,
                        tags=tags
                    )
                    self.characters[name] = char
                    imported_count += 1
            
            self.save()
            logging.info(f"从CSV导入了 {imported_count} 个角色")
            return True
        except Exception as e:
            logging.error(f"导入失败: {e}", exc_info=True)
            return False


# 全局角色库实例
_character_library_instance = None

def get_character_library() -> CharacterLibrary:
    """获取全局角色库实例"""
    global _character_library_instance
    if _character_library_instance is None:
        _character_library_instance = CharacterLibrary()
    return _character_library_instance


if __name__ == "__main__":
    # 测试代码
    lib = CharacterLibrary("test_library.json")
    
    # 添加测试角色
    char1 = Character(
        name="rumikid",
        image_paths=["images/rumikid_1.png", "images/rumikid_2.png"],
        aliases=["rumi", "kid"],
        tags=["主角", "男性"]
    )
    lib.add_character(char1)
    
    char2 = Character(
        name="jinu",
        image_paths=["images/jinu_1.png"],
        aliases=["jin"],
        tags=["主角", "女性"]
    )
    lib.add_character(char2)
    
    # 测试搜索
    results = lib.search_characters("rumi")
    print(f"搜索结果: {[c.name for c in results]}")
    
    # 测试使用计数
    lib.increment_character_usage("rumikid")
    lib.increment_character_usage("rumikid")
    
    # 统计信息
    stats = lib.get_statistics()
    print(f"统计: {stats['total_characters']} 个角色")

