"""
角色名提取和智能匹配模块
支持多种格式的角色名提取和智能匹配
"""

import re
import logging
from typing import List, Tuple, Dict, Optional
from difflib import SequenceMatcher


class CharacterNameExtractor:
    """角色名提取器 - 支持多种格式"""
    
    def __init__(self):
        self.logger = logging.getLogger(__name__)
    
    def extract_names(self, text: str) -> List[str]:
        """
        从文本中提取角色名
        
        支持的格式：
        1. "rumikid&jinu" → ["rumikid", "jinu"]
        2. "参考图1的rumikid" → ["rumikid"]
        3. "角色A和角色B" → ["角色A", "角色B"]
        4. "rumikid, jinu, character1" → ["rumikid", "jinu", "character1"]
        5. "山海经-土大款和菜花头" → ["土大款", "菜花头"]
        6. "rumikid & jinu & character" → ["rumikid", "jinu", "character"]
        
        Args:
            text: 输入文本（提示词）
        
        Returns:
            提取的角色名列表
        """
        if not text:
            return []
        
        names = []
        
        # 策略1: 分隔符提取（优先级最高）
        names.extend(self._extract_by_delimiters(text))
        
        # 策略2: 关键词模式提取
        names.extend(self._extract_by_keywords(text))
        
        # 策略3: 中文分词提取（针对"和"、"与"等连词）
        names.extend(self._extract_chinese_names(text))
        
        # 清理、去重和过滤
        names = self._clean_names(names)
        
        self.logger.info(f"从文本中提取角色名: '{text[:50]}...' → {names}")
        return names
    
    def _extract_by_delimiters(self, text: str) -> List[str]:
        """通过分隔符提取角色名"""
        names = []
        
        # 英文分隔符: &
        if '&' in text:
            parts = text.split('&')
            names.extend([p.strip() for p in parts])
        
        # 逗号分隔: ,、，
        elif ',' in text or '，' in text:
            text = text.replace('，', ',')
            parts = text.split(',')
            names.extend([p.strip() for p in parts])
        
        # 顿号分隔: 、
        elif '、' in text:
            parts = text.split('、')
            names.extend([p.strip() for p in parts])
        
        return names
    
    def _extract_by_keywords(self, text: str) -> List[str]:
        """通过关键词模式提取角色名"""
        names = []
        
        # 模式1: "参考图X的角色名"
        pattern1 = r'参考图\d*[的地]([A-Za-z\u4e00-\u9fa5]+)'
        matches = re.findall(pattern1, text)
        names.extend(matches)
        
        # 模式2: "角色名"、"人物名"
        pattern2 = r'角色([A-Za-z\u4e00-\u9fa5]+)'
        matches = re.findall(pattern2, text)
        names.extend(matches)
        
        pattern3 = r'人物([A-Za-z\u4e00-\u9fa5]+)'
        matches = re.findall(pattern3, text)
        names.extend(matches)
        
        # 模式4: "名为XXX"、"叫做XXX"
        pattern4 = r'(?:名为|叫做|名叫)([A-Za-z\u4e00-\u9fa5]+)'
        matches = re.findall(pattern4, text)
        names.extend(matches)
        
        # 模式5: 提取首字母大写的英文单词（可能是人名）
        pattern5 = r'\b([A-Z][a-z]+)\b'
        matches = re.findall(pattern5, text)
        # 过滤掉常见的非人名单词
        exclude = {'The', 'A', 'An', 'In', 'On', 'At', 'To', 'From', 'With'}
        names.extend([m for m in matches if m not in exclude])
        
        return names
    
    def _extract_chinese_names(self, text: str) -> List[str]:
        """提取中文连词连接的角色名"""
        names = []
        
        # 模式: "XXX和YYY"、"XXX与YYY"
        pattern1 = r'([A-Za-z\u4e00-\u9fa5]{2,10})(?:和|与)([A-Za-z\u4e00-\u9fa5]{2,10})'
        matches = re.findall(pattern1, text)
        for match in matches:
            names.extend(match)
        
        # 模式: "XXX-YYY"（如"山海经-土大款"）
        pattern2 = r'[\u4e00-\u9fa5]+-([A-Za-z\u4e00-\u9fa5]{2,10})'
        matches = re.findall(pattern2, text)
        names.extend(matches)
        
        return names
    
    def _clean_names(self, names: List[str]) -> List[str]:
        """清理和过滤角色名"""
        cleaned = []
        
        for name in names:
            # 去除首尾空格
            name = name.strip()
            
            # 去除特殊字符
            name = re.sub(r'[^\w\u4e00-\u9fa5]', '', name)
            
            # 长度过滤（2-20个字符）
            if 2 <= len(name) <= 20:
                cleaned.append(name)
        
        # 去重（保持顺序）
        seen = set()
        result = []
        for name in cleaned:
            if name not in seen:
                seen.add(name)
                result.append(name)
        
        return result


class SmartMatcher:
    """智能匹配器 - 从角色库匹配角色"""
    
    def __init__(self, character_library):
        """
        初始化智能匹配器
        
        Args:
            character_library: CharacterLibrary实例
        """
        self.library = character_library
        self.extractor = CharacterNameExtractor()
        self.logger = logging.getLogger(__name__)
    
    def match_prompt(self, prompt_text: str, max_results: int = 3) -> List[Tuple[object, int, str]]:
        """
        匹配提示词中的角色
        
        Args:
            prompt_text: 提示词文本
            max_results: 最多返回的结果数量
        
        Returns:
            [(Character对象, 匹配分数, 匹配类型), ...]
            匹配类型: "精确匹配"、"别名匹配"、"模糊匹配"
        """
        # 1. 提取角色名
        names = self.extractor.extract_names(prompt_text)
        
        if not names:
            self.logger.info(f"未能从提示词中提取角色名: {prompt_text[:50]}...")
            return []
        
        self.logger.info(f"提取到 {len(names)} 个角色名: {names}")
        
        # 2. 对每个角色名进行匹配
        all_matches = []
        
        for name in names:
            matches = self._match_single_name(name)
            all_matches.extend(matches)
        
        # 3. 去重（同一个角色只保留最高分）
        unique_matches = {}
        for character, score, match_type in all_matches:
            char_name = character.name
            if char_name not in unique_matches or score > unique_matches[char_name][1]:
                unique_matches[char_name] = (character, score, match_type)
        
        # 4. 排序（按分数降序）
        sorted_matches = sorted(
            unique_matches.values(),
            key=lambda x: (x[1], x[0].usage_count),  # 分数优先，使用次数次之
            reverse=True
        )
        
        # 5. 限制数量
        result = sorted_matches[:max_results]
        
        self.logger.info(f"匹配到 {len(result)} 个角色: {[(c.name, s, t) for c, s, t in result]}")
        return result
    
    def _match_single_name(self, name: str) -> List[Tuple[object, int, str]]:
        """
        匹配单个角色名
        
        Returns:
            [(Character对象, 匹配分数, 匹配类型), ...]
        """
        matches = []
        
        # 1. 精确匹配（100分）
        character = self.library.get_character(name)
        if character:
            matches.append((character, 100, "精确匹配"))
            return matches  # 精确匹配后直接返回
        
        # 2. 别名匹配（90分）
        character = self.library.get_character_by_alias(name)
        if character:
            matches.append((character, 90, "别名匹配"))
            return matches  # 别名匹配后直接返回
        
        # 3. 模糊匹配（70-85分）
        fuzzy_matches = self._fuzzy_match(name)
        matches.extend(fuzzy_matches)
        
        return matches
    
    def _fuzzy_match(self, name: str, threshold: float = 0.6) -> List[Tuple[object, int, str]]:
        """
        模糊匹配
        
        Args:
            name: 要匹配的角色名
            threshold: 相似度阈值（0-1）
        
        Returns:
            [(Character对象, 匹配分数, 匹配类型), ...]
        """
        matches = []
        
        for character in self.library.get_all_characters():
            # 与角色名比较
            similarity = self._calculate_similarity(name, character.name)
            
            if similarity >= threshold:
                score = int(70 + similarity * 15)  # 70-85分
                matches.append((character, score, f"模糊匹配({int(similarity*100)}%)"))
            
            # 与别名比较
            for alias in character.aliases:
                similarity = self._calculate_similarity(name, alias)
                if similarity >= threshold:
                    score = int(70 + similarity * 15)
                    matches.append((character, score, f"模糊匹配({int(similarity*100)}%)"))
                    break  # 同一个角色只匹配一次
        
        return matches
    
    def _calculate_similarity(self, str1: str, str2: str) -> float:
        """
        计算两个字符串的相似度
        
        Returns:
            相似度（0-1）
        """
        # 转为小写进行比较
        str1 = str1.lower()
        str2 = str2.lower()
        
        # 使用SequenceMatcher计算相似度
        return SequenceMatcher(None, str1, str2).ratio()
    
    def batch_match(self, prompts: List[Dict]) -> Dict[int, List[Tuple[object, int, str]]]:
        """
        批量匹配多个提示词
        
        Args:
            prompts: 提示词列表，每个元素是包含'prompt'键的字典
        
        Returns:
            {索引: [(Character对象, 匹配分数, 匹配类型), ...]}
        """
        results = {}
        
        for i, prompt_data in enumerate(prompts):
            prompt_text = prompt_data.get('prompt', '')
            matches = self.match_prompt(prompt_text)
            if matches:
                results[i] = matches
        
        return results


# 便捷函数
def extract_character_names(text: str) -> List[str]:
    """
    便捷函数：从文本中提取角色名
    
    Args:
        text: 输入文本
    
    Returns:
        角色名列表
    """
    extractor = CharacterNameExtractor()
    return extractor.extract_names(text)


def match_characters(text: str, character_library, max_results: int = 3) -> List[Tuple[object, int, str]]:
    """
    便捷函数：智能匹配角色
    
    Args:
        text: 提示词文本
        character_library: CharacterLibrary实例
        max_results: 最多返回结果数
    
    Returns:
        [(Character对象, 匹配分数, 匹配类型), ...]
    """
    matcher = SmartMatcher(character_library)
    return matcher.match_prompt(text, max_results)


if __name__ == "__main__":
    # 测试代码
    extractor = CharacterNameExtractor()
    
    # 测试用例
    test_cases = [
        "rumikid&jinu",
        "参考图1的rumikid",
        "角色A和角色B",
        "rumikid, jinu, character1",
        "山海经-土大款和菜花头",
        "A man named rumikid meets jinu in the forest",
        "红发女人和紫发女人",
        "土大款、菜花头、长裙小姐",
    ]
    
    print("=== 角色名提取测试 ===\n")
    for text in test_cases:
        names = extractor.extract_names(text)
        print(f"输入: {text}")
        print(f"提取: {names}\n")

