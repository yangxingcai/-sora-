"""
角色名提取和智能匹配模块
支持多种格式的角色名提取和智能匹配
新增：综合模糊匹配算法（编辑距离、拼音、序列匹配、词袋）
"""

import re
import logging
from typing import List, Tuple, Dict, Optional
from difflib import SequenceMatcher
try:
    from pypinyin import lazy_pinyin, Style
    PINYIN_AVAILABLE = True
except ImportError:
    PINYIN_AVAILABLE = False
    logging.warning("pypinyin未安装，拼音匹配功能不可用。安装：pip install pypinyin")


# ==================== 综合模糊匹配算法 ====================

def normalize_name(name: str) -> str:
    """
    名称标准化处理
    
    - 移除常见修饰词
    - 清理特殊字符
    - 转为小写
    - 移除空格
    - 移除常见后缀模式
    """
    # 移除修饰词
    modifiers = ['的', '之', '角色', '人物', '大人', '小孩', '先生', '女士', '小姐']
    for mod in modifiers:
        name = name.replace(mod, '')
    
    # 移除常见后缀模式（用下划线、括号分隔的）
    # 例如: "紫色长辫女性_调整 3D 动画风格图像" → "紫色长辫女性"
    #      "rumikid_v2" → "rumikid"
    #      "jinu (final)" → "jinu"
    if '_' in name:
        name = name.split('_')[0]  # 取下划线前的部分
    if '（' in name:
        name = name.split('（')[0]  # 取中文括号前的部分
    if '(' in name:
        name = name.split('(')[0]  # 取英文括号前的部分
    if '【' in name:
        name = name.split('【')[0]  # 取中文方括号前的部分
    if '[' in name:
        name = name.split('[')[0]  # 取英文方括号前的部分
    
    # 移除特殊字符（保留中英文字母和数字）
    name = re.sub(r'[^\w\u4e00-\u9fa5]', '', name)
    
    # 转小写
    name = name.lower()
    
    return name.strip()


def levenshtein_distance(s1: str, s2: str) -> int:
    """
    计算编辑距离（Levenshtein Distance）
    
    返回将s1转换为s2所需的最少编辑操作次数
    """
    if len(s1) < len(s2):
        return levenshtein_distance(s2, s1)
    
    if len(s2) == 0:
        return len(s1)
    
    previous_row = range(len(s2) + 1)
    for i, c1 in enumerate(s1):
        current_row = [i + 1]
        for j, c2 in enumerate(s2):
            # 插入、删除、替换的代价
            insertions = previous_row[j + 1] + 1
            deletions = current_row[j] + 1
            substitutions = previous_row[j] + (c1 != c2)
            current_row.append(min(insertions, deletions, substitutions))
        previous_row = current_row
    
    return previous_row[-1]


def edit_distance_similarity(s1: str, s2: str) -> float:
    """
    基于编辑距离的相似度（0-1）
    
    相似度 = 1 - (编辑距离 / 最大长度)
    """
    if not s1 or not s2:
        return 0.0
    
    distance = levenshtein_distance(s1, s2)
    max_len = max(len(s1), len(s2))
    
    return 1.0 - (distance / max_len)


def sequence_similarity(s1: str, s2: str) -> float:
    """
    序列匹配相似度（使用difflib）
    """
    return SequenceMatcher(None, s1, s2).ratio()


def bag_of_chars_similarity(s1: str, s2: str) -> float:
    """
    词袋（字符袋）相似度
    
    计算两个字符串中相同字符的比例
    """
    if not s1 or not s2:
        return 0.0
    
    set1 = set(s1)
    set2 = set(s2)
    
    intersection = len(set1 & set2)
    union = len(set1 | set2)
    
    return intersection / union if union > 0 else 0.0


def pinyin_similarity(s1: str, s2: str) -> float:
    """
    拼音相似度（仅对中文有效）
    
    如果pypinyin不可用，返回0
    """
    if not PINYIN_AVAILABLE:
        return 0.0
    
    # 检查是否包含中文
    has_chinese1 = bool(re.search(r'[\u4e00-\u9fa5]', s1))
    has_chinese2 = bool(re.search(r'[\u4e00-\u9fa5]', s2))
    
    if not (has_chinese1 or has_chinese2):
        return 0.0  # 都不是中文，拼音相似度为0
    
    try:
        # 转为拼音
        pinyin1 = ''.join(lazy_pinyin(s1, style=Style.NORMAL))
        pinyin2 = ''.join(lazy_pinyin(s2, style=Style.NORMAL))
        
        # 计算拼音的序列相似度
        return sequence_similarity(pinyin1, pinyin2)
    except Exception as e:
        logging.error(f"拼音相似度计算失败: {e}")
        return 0.0


def substring_match(s1: str, s2: str) -> float:
    """
    子串匹配相似度
    
    检查一个是否是另一个的子串
    优化：支持开头匹配，给予更高权重
    """
    if not s1 or not s2:
        return 0.0
    
    s1_lower = s1.lower()
    s2_lower = s2.lower()
    
    # 完全包含关系
    if s1_lower in s2_lower:
        ratio = len(s1_lower) / len(s2_lower)
        # 如果从开头匹配，给予额外加成
        if s2_lower.startswith(s1_lower):
            return min(ratio * 1.3, 1.0)  # 开头匹配给予30%加成
        return ratio
    elif s2_lower in s1_lower:
        ratio = len(s2_lower) / len(s1_lower)
        # 如果从开头匹配，给予额外加成
        if s1_lower.startswith(s2_lower):
            return min(ratio * 1.3, 1.0)  # 开头匹配给予30%加成
        return ratio
    else:
        return 0.0


def comprehensive_similarity(str1: str, str2: str) -> float:
    """
    综合相似度计算
    
    结合多种算法，加权计算最终相似度：
    - 编辑距离相似度 (30%)
    - 序列匹配相似度 (25%)
    - 词袋相似度 (20%)
    - 拼音相似度 (15%)
    - 子串匹配 (10%)
    
    Args:
        str1: 字符串1（查询）
        str2: 字符串2（候选）
    
    Returns:
        综合相似度（0-1）
    """
    if not str1 or not str2:
        return 0.0
    
    # 精确匹配
    if str1.lower() == str2.lower():
        return 1.0
    
    # 标准化
    norm1 = normalize_name(str1)
    norm2 = normalize_name(str2)
    
    # 标准化后精确匹配
    if norm1 == norm2:
        return 0.98
    
    # 计算各种相似度
    edit_sim = edit_distance_similarity(norm1, norm2)
    seq_sim = sequence_similarity(norm1, norm2)
    bag_sim = bag_of_chars_similarity(norm1, norm2)
    pin_sim = pinyin_similarity(str1, str2)  # 使用原始字符串（保留中文）
    sub_sim = substring_match(norm1, norm2)
    
    # 检测中文
    has_chinese1 = bool(re.search(r'[\u4e00-\u9fa5]', str1))
    has_chinese2 = bool(re.search(r'[\u4e00-\u9fa5]', str2))
    has_english1 = bool(re.search(r'[a-zA-Z]', str1))
    has_english2 = bool(re.search(r'[a-zA-Z]', str2))
    
    # 动态权重分配
    if pin_sim > 0.0 and ((has_chinese1 and has_english2) or (has_english1 and has_chinese2)):
        # 中英文混合场景：大幅提高拼音权重
        weights = {
            'edit': 0.15,
            'sequence': 0.15,
            'bag': 0.10,
            'pinyin': 0.45,  # 拼音权重45%
            'substring': 0.15  # 子串权重提高到15%
        }
    elif pin_sim > 0.0:
        # 有拼音但非混合场景（如：中文对中文）
        weights = {
            'edit': 0.20,
            'sequence': 0.20,
            'bag': 0.15,
            'pinyin': 0.30,  # 拼音权重30%
            'substring': 0.15  # 子串权重提高到15%
        }
    else:
        # 没有拼音相似度（纯英文等）
        weights = {
            'edit': 0.30,
            'sequence': 0.25,
            'bag': 0.15,
            'pinyin': 0.0,
            'substring': 0.30  # 子串权重大幅提高到30%
        }
    
    total_sim = (
        edit_sim * weights['edit'] +
        seq_sim * weights['sequence'] +
        bag_sim * weights['bag'] +
        pin_sim * weights['pinyin'] +
        sub_sim * weights['substring']
    )
    
    # 记录详细信息（调试用）- 注释掉以避免日志过多
    # logging.debug(
    #     f"相似度详情: '{str1}' vs '{str2}'\n"
    #     f"  标准化: '{norm1}' vs '{norm2}'\n"
    #     f"  编辑距离: {edit_sim:.3f}\n"
    #     f"  序列匹配: {seq_sim:.3f}\n"
    #     f"  词袋: {bag_sim:.3f}\n"
    #     f"  拼音: {pin_sim:.3f}\n"
    #     f"  子串: {sub_sim:.3f}\n"
    #     f"  → 综合: {total_sim:.3f}"
    # )
    
    return total_sim


def flexible_name_matching(query: str, candidate: str, threshold: float = 0.6) -> Tuple[bool, float, str]:
    """
    灵活的名称匹配（分层匹配策略）
    
    分层策略：
    1. 精确匹配 (1.0) → "完全匹配"
    2. 高阈值模糊匹配 (0.85+) → "高度相似"
    3. 中阈值模糊匹配 (0.70-0.84) → "较为相似"
    4. 低阈值宽松匹配 (threshold-0.69) → "可能相似"
    5. 拼音高度匹配 (拼音>0.7) → "拼音匹配"（特殊通道）
    
    Args:
        query: 查询名称（从提示词提取）
        candidate: 候选名称（角色库中的）
        threshold: 最低匹配阈值（默认0.6）
    
    Returns:
        (是否匹配, 相似度, 匹配级别)
    
    示例：
        >>> flexible_name_matching("rumi小孩", "rumikid", 0.6)
        (True, 0.87, "高度相似")
        
        >>> flexible_name_matching("吉努大人", "jinu", 0.6)
        (True, 0.72, "较为相似")
    """
    if not query or not candidate:
        return (False, 0.0, "无效输入")
    
    # 计算综合相似度
    similarity = comprehensive_similarity(query, candidate)
    
    # 特殊通道：如果拼音相似度很高，直接认为匹配
    pin_sim = pinyin_similarity(query, candidate)
    if pin_sim >= 0.70:  # 拼音相似度>=70%
        # 使用拼音相似度作为最终相似度
        final_sim = max(similarity, pin_sim * 0.8)  # 拼音高度匹配给予80%权重
        return (True, final_sim, "拼音匹配")
    elif pin_sim >= 0.55:  # 拼音相似度55-69%
        # 适当提升相似度
        final_sim = max(similarity, pin_sim * 0.7)
        if final_sim >= threshold:
            return (True, final_sim, "拼音近似")
    
    # 分层判断
    if similarity >= 0.98:
        return (True, similarity, "完全匹配")
    elif similarity >= 0.85:
        return (True, similarity, "高度相似")
    elif similarity >= 0.70:
        return (True, similarity, "较为相似")
    elif similarity >= threshold:
        return (True, similarity, "可能相似")
    else:
        return (False, similarity, "不相似")


# ==================== 测试函数 ====================

def test_fuzzy_matching():
    """测试模糊匹配算法"""
    test_cases = [
        # (查询, 候选, 预期结果)
        ("rumi小孩", "rumikid", True),
        ("RumiKid", "rumikid", True),
        ("鲁米小孩", "rumikid", True),
        ("jinu大人", "jinu", True),
        ("吉努大人", "jinu", True),
        ("rumikid", "rumikid", True),
        ("红发女人", "红发女性", True),
        ("土大款", "土大款大汉", True),
        ("完全不同", "totally different", False),
    ]
    
    print("=" * 60)
    print("模糊匹配算法测试")
    print("=" * 60)
    
    for query, candidate, expected in test_cases:
        matched, similarity, level = flexible_name_matching(query, candidate, threshold=0.6)
        
        status = "✅" if matched == expected else "❌"
        print(f"\n{status} 查询: '{query}' → 候选: '{candidate}'")
        print(f"   相似度: {similarity:.3f} | 级别: {level} | 匹配: {matched}")
        
        if matched != expected:
            print(f"   ⚠️  预期: {expected}, 实际: {matched}")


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
        
        self.logger.info(f"📝 开始从文本提取角色名: '{text[:60]}...'")
        
        names = []
        
        # 策略1: 分隔符提取（优先级最高）
        self.logger.info(f"  → 策略1: 分隔符提取...")
        delimiter_names = self._extract_by_delimiters(text)
        if delimiter_names:
            self.logger.info(f"    ✅ 提取到: {delimiter_names}")
            names.extend(delimiter_names)
        else:
            self.logger.info(f"    ❌ 未提取到")
        
        # 策略2: 关键词模式提取
        self.logger.info(f"  → 策略2: 关键词模式提取...")
        keyword_names = self._extract_by_keywords(text)
        if keyword_names:
            self.logger.info(f"    ✅ 提取到: {keyword_names}")
            names.extend(keyword_names)
        else:
            self.logger.info(f"    ❌ 未提取到")
        
        # 策略3: 中文分词提取（针对"和"、"与"等连词）
        self.logger.info(f"  → 策略3: 中文分词提取...")
        chinese_names = self._extract_chinese_names(text)
        if chinese_names:
            self.logger.info(f"    ✅ 提取到: {chinese_names}")
            names.extend(chinese_names)
        else:
            self.logger.info(f"    ❌ 未提取到")
        
        # 策略4: 回退策略 - 如果前面都失败，尝试提取可能的角色名
        if not names:
            self.logger.info(f"  → 策略4: 回退策略（提取可能的角色名）...")
            fallback_names = self._extract_fallback_names(text)
            if fallback_names:
                self.logger.info(f"    ✅ 提取到: {fallback_names}")
                names.extend(fallback_names)
            else:
                self.logger.info(f"    ❌ 未提取到")
        
        # 清理、去重和过滤
        self.logger.info(f"  → 清理前: {names}")
        names = self._clean_names(names)
        self.logger.info(f"  → 清理后: {names}")
        
        if names:
            self.logger.info(f"✅ 最终提取角色名: {names}")
        else:
            self.logger.warning(f"❌ 未能提取任何角色名")
        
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
        
        # 模式2: "角色X"、"角色名"
        # ⚠️ 重要修复：保留完整的"角色X"，同时也提取"X"
        # 这样既能匹配"角色A"，也能匹配"A"
        pattern2 = r'(角色[A-Za-z0-9\u4e00-\u9fa5]{1,10})'
        matches = re.findall(pattern2, text)
        for match in matches:
            names.append(match)  # 添加"角色A"
            # 同时也提取后面的部分"A"，以兼容两种命名方式
            name_part = match.replace('角色', '')
            if name_part:
                names.append(name_part)
        
        # 模式3: "人物X"、"人物名"
        # 同样保留完整的"人物X"
        pattern3 = r'(人物[A-Za-z0-9\u4e00-\u9fa5]{1,10})'
        matches = re.findall(pattern3, text)
        for match in matches:
            names.append(match)  # 添加"人物A"
            name_part = match.replace('人物', '')
            if name_part:
                names.append(name_part)
        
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
        
        # 模式6: "X角色"（后置形式）
        # 保留完整的"X角色"
        pattern6 = r'([A-Za-z0-9\u4e00-\u9fa5]{1,10}角色)'
        matches = re.findall(pattern6, text)
        for match in matches:
            names.append(match)  # 添加"C角色"
            name_part = match.replace('角色', '')
            if name_part:
                names.append(name_part)  # 同时添加"C"
        
        # 模式7: "X人物"（后置形式）
        pattern7 = r'([A-Za-z0-9\u4e00-\u9fa5]{1,10}人物)'
        matches = re.findall(pattern7, text)
        for match in matches:
            names.append(match)  # 添加"C人物"
            name_part = match.replace('人物', '')
            if name_part:
                names.append(name_part)  # 同时添加"C"
        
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
    
    def _extract_fallback_names(self, text: str) -> List[str]:
        """
        回退策略：从文本中提取可能的角色名
        
        适用场景：
        - "紫色长辫子女性在跳舞" → ["紫色长辫子女性"]
        - "一个rumikid" → ["rumikid"]
        - "角色A出现了" → ["角色A"]
        
        策略：
        1. 移除常见动词和介词
        2. 提取连续的中英文词组（3-15字符）
        3. 优先提取开头的词组
        """
        names = []
        
        # 移除常见的描述性词汇和动词
        stop_words = [
            '在', '了', '的', '是', '有', '着', '和', '与', '或', '及',
            '到', '从', '向', '往', '给', '为', '被', '把', '让', '使',
            '一个', '两个', '三个', '多个', '几个', '这个', '那个',
            '正在', '正', '在', '了', '过', '着',
            '跳舞', '唱歌', '奔跑', '行走', '站立', '坐着', '躺着',
            '出现', '消失', '来了', '去了', '回来', '过来', '过去',
        ]
        
        # 创建清理后的文本
        cleaned_text = text
        for word in stop_words:
            cleaned_text = cleaned_text.replace(word, ' ')
        
        # 提取连续的中英文词组（3-15字符）
        # 匹配：连续的中文+英文+数字，长度3-15
        pattern = r'([A-Za-z\u4e00-\u9fa5]{3,15})'
        matches = re.findall(pattern, cleaned_text)
        
        for match in matches:
            match = match.strip()
            if match:
                names.append(match)
        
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
        # 🔍 详细调试日志 - 开始
        self.logger.info("=" * 80)
        self.logger.info(f"🔍 开始匹配提示词: {prompt_text}")
        self.logger.info("=" * 80)
        
        # 1. 提取角色名
        names = self.extractor.extract_names(prompt_text)
        
        if not names:
            self.logger.warning(f"❌ 未能从提示词中提取角色名: {prompt_text[:50]}...")
            self.logger.warning("💡 提示: 检查提示词格式，确保包含明确的角色名称")
            return []
        
        self.logger.info(f"✅ 提取到 {len(names)} 个角色名: {names}")
        
        # 2. 对每个角色名进行匹配
        all_matches = []
        
        for idx, name in enumerate(names, 1):
            self.logger.info(f"\n--- 匹配角色名 {idx}/{len(names)}: '{name}' ---")
            matches = self._match_single_name(name)
            
            if matches:
                self.logger.info(f"  ✅ '{name}' 匹配到 {len(matches)} 个结果")
                for char, score, match_type in matches:
                    self.logger.info(f"    - {char.name} (分数: {score}, 类型: {match_type})")
            else:
                self.logger.warning(f"  ❌ '{name}' 未找到匹配")
            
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
        
        self.logger.info("\n" + "=" * 80)
        if result:
            self.logger.info(f"🎉 最终匹配到 {len(result)} 个角色:")
            for char, score, match_type in result:
                self.logger.info(f"  ✅ {char.name} (分数: {score}, 类型: {match_type})")
        else:
            self.logger.warning("❌ 最终未找到任何匹配结果")
        self.logger.info("=" * 80)
        
        return result
    
    def _match_single_name(self, name: str) -> List[Tuple[object, int, str]]:
        """
        匹配单个角色名
        
        Returns:
            [(Character对象, 匹配分数, 匹配类型), ...]
        """
        matches = []
        
        self.logger.info(f"  🔍 尝试匹配: '{name}'")
        
        # 1. 精确匹配（100分）
        self.logger.info(f"    → 策略1: 精确匹配...")
        character = self.library.get_character(name)
        if character:
            self.logger.info(f"    ✅ 精确匹配成功: {character.name}")
            matches.append((character, 100, "精确匹配"))
            return matches  # 精确匹配后直接返回
        else:
            self.logger.info(f"    ❌ 精确匹配失败")
        
        # 2. 别名匹配（90分）
        self.logger.info(f"    → 策略2: 别名匹配...")
        character = self.library.get_character_by_alias(name)
        if character:
            self.logger.info(f"    ✅ 别名匹配成功: {character.name}")
            matches.append((character, 90, "别名匹配"))
            return matches  # 别名匹配后直接返回
        else:
            self.logger.info(f"    ❌ 别名匹配失败")
        
        # 3. 模糊匹配（70-85分）
        self.logger.info(f"    → 策略3: 模糊匹配...")
        fuzzy_matches = self._fuzzy_match(name)
        matches.extend(fuzzy_matches)
        
        if not fuzzy_matches:
            self.logger.warning(f"    ❌ 模糊匹配也失败，该角色名无法匹配")
        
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
        
        # 对于短名称（1-2个字符），降低阈值以提高匹配率
        if len(name) <= 2:
            adjusted_threshold = max(0.5, threshold - 0.15)  # 降低0.15
            self.logger.info(f"      ⚠️ 检测到短名称 '{name}'，调整阈值: {threshold:.2f} → {adjusted_threshold:.2f}")
        else:
            adjusted_threshold = threshold
        
        self.logger.info(f"      → 模糊匹配阈值: {adjusted_threshold:.2f}")
        self.logger.info(f"      → 角色库中共有 {len(self.library.get_all_characters())} 个角色")
        
        all_similarities = []  # 用于收集所有相似度，便于调试
        
        for character in self.library.get_all_characters():
            # 与角色名比较
            similarity = self._calculate_similarity(name, character.name)
            all_similarities.append((character.name, similarity))
            
            # 只记录匹配成功的，避免日志过多导致UI卡顿
            # self.logger.debug(f"        - '{name}' vs '{character.name}': 相似度 {similarity:.3f}")
            
            if similarity >= adjusted_threshold:
                score = int(70 + similarity * 15)  # 70-85分
                self.logger.info(f"        ✅ 匹配成功: {character.name} (相似度: {similarity:.3f}, 分数: {score})")
                matches.append((character, score, f"模糊匹配({int(similarity*100)}%)"))
            
            # 与别名比较
            for alias in character.aliases:
                similarity = self._calculate_similarity(name, alias)
                all_similarities.append((f"{character.name}(别名:{alias})", similarity))
                
                # 只记录匹配成功的，避免日志过多
                # self.logger.debug(f"        - '{name}' vs '{alias}' (别名): 相似度 {similarity:.3f}")
                
                if similarity >= adjusted_threshold:
                    score = int(70 + similarity * 15)
                    self.logger.info(f"        ✅ 别名匹配成功: {character.name} (别名: {alias}, 相似度: {similarity:.3f}, 分数: {score})")
                    matches.append((character, score, f"模糊匹配({int(similarity*100)}%)"))
                    break  # 同一个角色只匹配一次
        
        # 显示前5个最相似的角色（即使未达到阈值）
        if not matches:
            all_similarities.sort(key=lambda x: x[1], reverse=True)
            self.logger.warning(f"      ⚠️ 未找到相似度 >= {adjusted_threshold:.2f} 的匹配")
            self.logger.info(f"      📊 最接近的5个角色:")
            for char_name, sim in all_similarities[:5]:
                self.logger.info(f"        - {char_name}: {sim:.3f}")
        
        return matches
    
    def _calculate_similarity(self, str1: str, str2: str) -> float:
        """
        综合相似度计算（使用新的智能算法）
        
        Returns:
            相似度（0-1）
        """
        return comprehensive_similarity(str1, str2)
    
    def flexible_name_matching(self, query: str, candidate: str, threshold: float = 0.6) -> Tuple[bool, float, str]:
        """
        灵活的名称匹配（分层匹配策略）
        
        Args:
            query: 查询名称（从提示词提取的）
            candidate: 候选名称（角色库中的）
            threshold: 最低阈值
        
        Returns:
            (是否匹配, 相似度, 匹配级别)
        """
        return flexible_name_matching(query, candidate, threshold)
    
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
    import sys
    
    # 设置日志级别
    logging.basicConfig(level=logging.INFO)
    
    print("\n" + "=" * 70)
    print("智能角色匹配系统 - 测试程序")
    print("=" * 70)
    
    # 选择测试模式
    if len(sys.argv) > 1 and sys.argv[1] == "fuzzy":
        # 测试模糊匹配算法
        test_fuzzy_matching()
    else:
        # 测试角色名提取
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
        
        print("\n=== 角色名提取测试 ===\n")
        for text in test_cases:
            names = extractor.extract_names(text)
            print(f"输入: {text}")
            print(f"提取: {names}\n")
        
        print("\n" + "=" * 70)
        print("提示：运行 'python character_matcher.py fuzzy' 测试模糊匹配")
        print("=" * 70)

