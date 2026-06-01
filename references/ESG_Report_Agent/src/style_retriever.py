"""
style_retriever.py — 風格知識庫向量檢索

使用 SentenceTransformer（本地，無 API 費用）：
  - 初始化時預算全部 Style KB embeddings（一次性）
  - 查詢時只需算一次 query embedding
  - 先過濾相同 topic，再用餘弦相似度排序，回傳 Top-K
"""

import json
import sys
import numpy as np
from pathlib import Path

project_root = Path(__file__).resolve().parent.parent
sys.path.append(str(project_root))

from src.config import STYLE_KB_PATH, EMBEDDING_MODEL, COMPANY_SECTORS, OLLAMA_BASE_URL


def _is_ollama_model(model_name: str) -> bool:
    """Ollama 模型名稱包含冒號（如 qwen3-embedding:8b），HuggingFace 模型名稱不含冒號。"""
    return ":" in model_name


class _OllamaEmbedder:
    """用 Ollama /v1/embeddings 端點取得 embedding，介面與 SentenceTransformer 相容。"""

    def __init__(self, model: str, base_url: str):
        from openai import OpenAI
        self.client = OpenAI(base_url=base_url, api_key="ollama")
        self.model  = model

    def encode(self, texts: list[str], normalize_embeddings: bool = True, **kwargs) -> np.ndarray:
        resp = self.client.embeddings.create(model=self.model, input=texts)
        vecs = np.array([d.embedding for d in resp.data], dtype=np.float32)
        if normalize_embeddings:
            norms = np.linalg.norm(vecs, axis=1, keepdims=True)
            norms = np.where(norms == 0, 1.0, norms)
            vecs = vecs / norms
        return vecs


class StyleRetriever:
    def __init__(self):
        if not STYLE_KB_PATH.exists():
            raise FileNotFoundError(f"找不到風格知識庫: {STYLE_KB_PATH}")

        with open(STYLE_KB_PATH, "r", encoding="utf-8") as f:
            raw_kb = json.load(f)

        # 只保留 quality_check="pass" 的記錄
        self.style_kb = [r for r in raw_kb if r.get("quality_check") == "pass"]
        topics = sorted(set(r.get("topic", "") for r in self.style_kb))
        print(f"  Style KB 載入完成，{len(self.style_kb)} 筆（quality=pass），涵蓋主題: {topics}")

        # 選擇 Embedder
        print(f"  載入 Embedding 模型：{EMBEDDING_MODEL}")
        if _is_ollama_model(EMBEDDING_MODEL):
            self.model = _OllamaEmbedder(EMBEDDING_MODEL, OLLAMA_BASE_URL)
            print(f"  → 使用 Ollama Embedding API")
        else:
            from sentence_transformers import SentenceTransformer
            self.model = SentenceTransformer(EMBEDDING_MODEL)
            print(f"  → 使用 SentenceTransformer（本地）")

        # 預算所有 KB embeddings（只在 init 時執行一次）
        texts = [r.get("normalized_text", "") for r in self.style_kb]
        self.kb_embeddings = self.model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
        print(f"  KB Embeddings 預算完成（shape: {self.kb_embeddings.shape}）")

    def retrieve_top_k(self, query: str, topic: str, top_k: int = 3) -> list[dict]:
        """
        根據 query 與 topic，從 Style KB 檢索最相似的前 K 篇風格範本。

        流程：
          1. 過濾相同 topic（每主題約 10-12 筆）
          2. 計算 query embedding（1 次）
          3. 在 topic 候選中做餘弦相似度排序
          4. 回傳 top_k 結果（附 style_cosine_score 和 source_industry）
        """
        # 找出同 topic 的索引
        topic_indices = [i for i, r in enumerate(self.style_kb) if r.get("topic") == topic]
        if not topic_indices:
            raise ValueError(f"Style KB 中找不到主題 '{topic}' 的範本")

        print(f"  [{topic}] {len(topic_indices)} 筆候選，計算相似度...")

        # 計算 query embedding
        query_emb = self.model.encode([query], normalize_embeddings=True)[0]

        # 餘弦相似度（已正規化，直接內積）
        topic_embs = self.kb_embeddings[topic_indices]
        scores     = topic_embs @ query_emb  # shape: (n_candidates,)

        # 取 top-k
        top_k_actual = min(top_k, len(topic_indices))
        top_indices  = np.argsort(scores)[::-1][:top_k_actual]

        results = []
        for rank, idx in enumerate(top_indices):
            kb_idx = topic_indices[idx]
            item   = dict(self.style_kb[kb_idx])  # 淺拷貝
            source_company = item.get("source_company", "")
            item["source_industry"]   = COMPANY_SECTORS.get(source_company, "unknown")
            item["style_cosine_score"] = round(float(scores[idx]), 4)
            item["rank"] = rank + 1
            print(f"    #{rank+1} {source_company} [{item['source_industry']}] "
                  f"score={item['style_cosine_score']:.4f}")
            results.append(item)

        return results
