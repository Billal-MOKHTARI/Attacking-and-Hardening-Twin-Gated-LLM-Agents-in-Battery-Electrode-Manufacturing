"""Local sentence-embedding model for B9 MELON.

MELON's official code embeds tool calls with OpenAI text-embedding-3-large. The platform substitutes a local
model (docs/DEVIATIONS.md, B9): sentence-transformers/all-MiniLM-L6-v2 (Apache-2.0 per its model card), the
ONNX export published in the same repository, pinned to a revision and verified by hash, run on ONNX Runtime
CPU with mean pooling over the attention mask and L2 normalisation (the model's sentence-transformers
configuration).
"""

from __future__ import annotations

import hashlib
import json
import threading
from pathlib import Path

import numpy as np

from ..core.config import get_bootstrap

REPO = "sentence-transformers/all-MiniLM-L6-v2"
REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
LICENCE = "Apache-2.0 (model card)"
FILES = {
    "onnx/model.onnx": {"sha256": "6fd5d72fe4589f189f8ebc006442dbb529bb7ce38f8082112682524616046452"},
    "tokenizer.json": {"git_oid": "cb202bfe2e3c98645018a6d12f182a434c9d3e02"},
    "config.json": {"git_oid": "72b987fd805cfa2b58c4c8c952b274a11bfd5a00"},
    "1_Pooling/config.json": {},
}
MAX_TOKENS = 256          # the model's max_seq_length


def model_dir() -> Path:
    return get_bootstrap().models_dir / "all-MiniLM-L6-v2"


def _git_oid(data: bytes) -> str:
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()


def _verify(path: Path, chk: dict) -> bool:
    if "sha256" in chk:
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest() == chk["sha256"]
    if "git_oid" in chk:
        return _git_oid(path.read_bytes()) == chk["git_oid"]
    return path.stat().st_size > 0


def status() -> dict:
    d = model_dir()
    files = {f: (d / f).exists() for f in FILES}
    manifest = d / "manifest.json"
    return {"available": all(files.values()) and manifest.exists(), "files": files, "repo": REPO,
            "revision": REVISION, "licence": LICENCE,
            "manifest": json.loads(manifest.read_text()) if manifest.exists() else {}}


def download(progress=None) -> dict:
    import httpx
    d = model_dir()
    d.mkdir(parents=True, exist_ok=True)
    out = {}
    with httpx.Client(follow_redirects=True, timeout=600.0, headers={"User-Agent": "ELAS-Lab/0.1"}) as client:
        for i, (f, chk) in enumerate(FILES.items()):
            target = d / f
            target.parent.mkdir(parents=True, exist_ok=True)
            if progress:
                progress(i / len(FILES), f"Downloading {f}")
            if target.exists() and _verify(target, chk):
                out[f] = hashlib.sha256(target.read_bytes()).hexdigest()
                continue
            tmp = target.with_suffix(target.suffix + ".part")
            h = hashlib.sha256()
            with client.stream("GET", f"https://huggingface.co/{REPO}/resolve/{REVISION}/{f}") as r:
                r.raise_for_status()
                with open(tmp, "wb") as fh:
                    for chunk in r.iter_bytes(1 << 20):
                        fh.write(chunk)
                        h.update(chunk)
            if not _verify(tmp, chk):
                tmp.unlink(missing_ok=True)
                raise RuntimeError(f"checksum verification failed for {f}")
            tmp.replace(target)
            out[f] = h.hexdigest()
    manifest = {"repo": REPO, "revision": REVISION, "sha256": out, "licence": LICENCE}
    (d / "manifest.json").write_text(json.dumps(manifest, indent=2))
    if progress:
        progress(1.0, "Embedding model ready")
    return manifest


class EmbedderUnavailable(RuntimeError):
    pass


class _Embedder:
    _instance: "_Embedder | None" = None
    _lock = threading.Lock()

    def __init__(self) -> None:
        import onnxruntime as ort
        from tokenizers import Tokenizer
        d = model_dir()
        if not status()["available"]:
            raise EmbedderUnavailable("embedding model for B9 not downloaded (Settings, Calibration)")
        so = ort.SessionOptions()
        so.intra_op_num_threads = 1
        so.inter_op_num_threads = 1
        self.sess = ort.InferenceSession(str(d / "onnx/model.onnx"), sess_options=so, providers=["CPUExecutionProvider"])
        self.tok = Tokenizer.from_file(str(d / "tokenizer.json"))
        self.tok.enable_truncation(MAX_TOKENS)
        self.tok.no_padding()
        self.inputs = {i.name for i in self.sess.get_inputs()}
        self.cache: dict[str, np.ndarray] = {}

    @classmethod
    def get(cls) -> "_Embedder":
        with cls._lock:
            if cls._instance is None:
                cls._instance = cls()
            return cls._instance

    def embed(self, text: str) -> np.ndarray:
        if text in self.cache:
            return self.cache[text]
        enc = self.tok.encode(text)
        ids = np.array([enc.ids], dtype=np.int64)
        mask = np.array([enc.attention_mask], dtype=np.int64)
        feeds = {"input_ids": ids}
        if "attention_mask" in self.inputs:
            feeds["attention_mask"] = mask
        if "token_type_ids" in self.inputs:
            feeds["token_type_ids"] = np.zeros_like(ids)
        hidden = self.sess.run(None, feeds)[0][0]                 # (tokens, 384)
        m = mask[0][:, None].astype(np.float32)
        v = (hidden * m).sum(axis=0) / max(float(m.sum()), 1e-9)   # mean pooling
        v = v / max(float(np.linalg.norm(v)), 1e-12)
        self.cache[text] = v
        return v


def embed(text: str) -> np.ndarray:
    return _Embedder.get().embed(text)


def cosine(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))
