# -*- coding: utf-8 -*-
"""
重排序模块
使用交叉编码器对召回结果进行精排
"""

import os
import time
from typing import List, Dict, Any, Optional
import numpy as np
import torch


class Reranker:
    """重排序器"""

    DEFAULT_MODEL = "BAAI/bge-reranker-base"

    def __init__(self, model_name: str = None, device: str = "cpu"):
        """
        初始化重排序器

        Args:
            model_name: 重排序模型名称
            device: 设备类型 "cpu" 或 "cuda"
        """
        self.model_name = model_name or self.DEFAULT_MODEL
        self.device = device
        self._model = None
        self._tokenizer = None
        self._model_loading = False
        self._model_loaded = False

    def _load_model(self):
        """延迟加载模型"""
        if self._model_loaded or self._model_loading:
            return

        self._model_loading = True

        try:
            import os
            os.environ['HF_HUB_OFFLINE'] = '1'
            os.environ['TRANSFORMERS_OFFLINE'] = '1'

            from transformers import AutoModelForSequenceClassification, AutoTokenizer

            # 查找本地模型
            local_model_path = self._find_local_model()
            if local_model_path:
                self._tokenizer = AutoTokenizer.from_pretrained(local_model_path)
                self._model = AutoModelForSequenceClassification.from_pretrained(local_model_path)
            else:
                self._tokenizer = AutoTokenizer.from_pretrained(self.model_name)
                self._model = AutoModelForSequenceClassification.from_pretrained(self.model_name)

            if self.device == "cuda" and hasattr(self._model, 'to'):
                self._model = self._model.to("cuda")

            self._model.eval()
            self._model_loaded = True

        except Exception as e:
            self._model = None
            self._tokenizer = None
        finally:
            self._model_loading = False

    def _find_local_model(self) -> Optional[str]:
        """查找本地模型路径"""
        import os

        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        possible_paths = [
            os.path.join(project_root, "models", "bge-reranker-base"),
            os.path.join(project_root, "shop_manager", "bge-reranker-base"),
            os.path.join(project_root, "bge-reranker-base"),
            os.path.expanduser("~/.cache/huggingface/hub/models--BAAI--bge-reranker-base"),
        ]

        for path in possible_paths:
            normalized = os.path.normpath(path)
            if os.path.exists(normalized) and os.path.isdir(normalized):
                has_model = any(f.endswith('.bin') or f.endswith('.safetensors') or f.endswith('.pt') for f in os.listdir(normalized) if os.path.isfile(os.path.join(normalized, f)))
                if has_model:
                    print(f"[RERANKER] 找到本地模型: {normalized}")
                    return normalized

        print(f"[RERANKER] 未找到本地模型，当前搜索路径: {possible_paths}")
        return None

    def rerank(self,
               query: str,
               results: List[Dict[str, Any]],
               top_k: int = 10) -> List[Dict[str, Any]]:
        """
        对检索结果进行重排序

        Args:
            query: 查询文本
            results: 检索结果列表
            top_k: 返回结果数量

        Returns:
            重排序后的结果列表
        """
        if not results:
            return []

        if not self._model_loaded:
            self._load_model()

        if self._model is None or self._tokenizer is None:
            return results[:top_k]

        start_time = time.time()

        # 准备查询-文档对
        pairs = []
        for result in results:
            content = result.get("content", "")
            title = result.get("title", "")
            # 移除可能存在的【标题】前缀
            if content.startswith('【') and '】' in content:
                content = content.split('】', 1)[1].strip()
            # 组合标题和内容，用冒号分隔
            doc_text = f"{title}: {content}" if title else content
            pairs.append([query, doc_text[:512]])

        try:
            # 编码
            print(f"[RERANK DEBUG] 准备编码 {len(pairs)} 个文档对")
            self._model.eval()
            with torch.no_grad():
                inputs = self._tokenizer(pairs, padding=True, truncation=True, max_length=512, return_tensors="pt")

                if self.device == "cuda" and hasattr(inputs, 'to'):
                    inputs = {k: v.to("cuda") for k, v in inputs.items()}

                outputs = self._model(**inputs)
                scores = outputs.logits.squeeze(-1).numpy()

            print(f"[RERANK DEBUG] 获取到 {len(scores)} 个分数: {scores[:5]}")

            # 更新结果分数
            for i, result in enumerate(results):
                result["rerank_score"] = float(scores[i])
                result["original_score"] = result.get("hybrid_score", result.get("vector_score", 0))

            # 按重排序分数排序
            results.sort(key=lambda x: x.get("rerank_score", 0), reverse=True)

            return results[:top_k]

        except Exception as e:
            return results[:top_k]

    def is_ready(self) -> bool:
        """检查模型是否已加载"""
        return self._model_loaded and self._model is not None

    def unload(self):
        """卸载模型释放内存"""
        if self._model:
            del self._model
            self._model = None
        if self._tokenizer:
            del self._tokenizer
            self._tokenizer = None
        self._model_loaded = False


def create_reranker(model_name: str = None, device: str = "cpu") -> Reranker:
    """
    创建重排序器实例

    Args:
        model_name: 模型名称
        device: 设备类型

    Returns:
        Reranker实例
    """
    return Reranker(model_name, device)
