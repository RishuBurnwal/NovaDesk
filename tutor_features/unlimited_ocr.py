"""
Baidu Unlimited-OCR — One-shot long-horizon document parsing.

Uses the Baidu Unlimited-OCR model via HuggingFace Transformers for
state-of-the-art OCR on screenshots and documents.

This is a vision-language model (3B MoE, ~500M active params) that
can parse entire documents in a single forward pass using R-SWA
(Reference Sliding Window Attention) for constant-memory long-context.

Requirements (GPU + CUDA recommended):
    pip install torch torchvision transformers Pillow einops addict easydict

Model: baidu/Unlimited-OCR (HuggingFace)

If no GPU is available, the module returns empty results gracefully.
"""

from __future__ import annotations

import io
import os
import re
import tempfile
from typing import Optional


# Lazy global — loaded once on first use
_ocr_model = None
_ocr_tokenizer = None


def _load_model():
    """Lazy-load the Unlimited-OCR model via HuggingFace Transformers."""
    global _ocr_model, _ocr_tokenizer

    if _ocr_model is not None:
        return _ocr_model, _ocr_tokenizer

    try:
        import torch
        from transformers import AutoModel, AutoTokenizer
    except ImportError:
        return None, None

    # Check CUDA availability
    if not torch.cuda.is_available():
        # No GPU — can't run this model
        return None, None

    try:
        model_name = os.getenv("OCR_MODEL", "baidu/Unlimited-OCR")
        tokenizer = AutoTokenizer.from_pretrained(
            model_name, trust_remote_code=True
        )
        model = AutoModel.from_pretrained(
            model_name,
            trust_remote_code=True,
            use_safetensors=True,
            torch_dtype=torch.bfloat16,
        )
        model = model.eval().cuda()
        _ocr_model = model
        _ocr_tokenizer = tokenizer
        return model, tokenizer
    except Exception:
        return None, None


# Regex to detect OCR-worthy queries (same as old ocr.py)
OCR_TRIGGER_RE = re.compile(
    r"\b(read|what does|what is|recite)\s+"
    r"(it|that|this|the\s+(text|line|error|message|code|cell|paragraph))\b",
    re.IGNORECASE,
)


def needs_ocr(query: str) -> bool:
    """Check if the user's query should trigger OCR."""
    return OCR_TRIGGER_RE.search(query) is not None


def run_ocr(jpeg_bytes: bytes) -> str:
    """
    Extract text from a JPEG screenshot using Baidu Unlimited-OCR.

    Args:
        jpeg_bytes: JPEG image bytes.

    Returns:
        Extracted text string, or empty string on failure.
    """
    model, tokenizer = _load_model()
    if model is None or tokenizer is None:
        return ""  # GPU not available or model failed to load

    # Save JPEG bytes to a temp file for the model
    tmp_dir = tempfile.mkdtemp(prefix="novadesk_ocr_")
    tmp_path = os.path.join(tmp_dir, "screenshot.jpg")
    try:
        with open(tmp_path, "wb") as f:
            f.write(jpeg_bytes)

        # Use gundam config for single images (screenshots)
        # gundam: base_size=1024, image_size=640, crop_mode=True
        result = model.infer(
            tokenizer,
            prompt="<image>document parsing. Extract all text visible in this screenshot.",
            image_file=tmp_path,
            output_path=tmp_dir,
            base_size=1024,
            image_size=640,
            crop_mode=True,
            max_length=32768,
            no_repeat_ngram_size=35,
            ngram_window=128,
            save_results=True,
        )

        # The model saves results to output_path as files
        # Read the result from the output directory
        return _read_output(tmp_dir)

    except Exception:
        return ""
    finally:
        # Clean up temp files
        try:
            import shutil
            shutil.rmtree(tmp_dir, ignore_errors=True)
        except Exception:
            pass


def _read_output(output_dir: str) -> str:
    """Read the model's output text from the output directory."""
    collected = []
    try:
        for fname in sorted(os.listdir(output_dir)):
            if fname.endswith(".txt") or fname.endswith(".md"):
                with open(os.path.join(output_dir, fname), "r", encoding="utf-8") as f:
                    collected.append(f.read().strip())
    except Exception:
        pass

    # If no files found, try to find any result file
    if not collected:
        try:
            for fname in sorted(os.listdir(output_dir)):
                path = os.path.join(output_dir, fname)
                if os.path.isfile(path) and os.path.getsize(path) > 0:
                    with open(path, "r", encoding="utf-8", errors="replace") as f:
                        collected.append(f.read().strip())
        except Exception:
            pass

    return "\n".join(collected).strip()


def format_for_prompt(text: str) -> str:
    """Format OCR text for injection into the LLM system prompt."""
    if not text.strip():
        return ""
    return (
        f"\n\n[OCR-EXTRACTED TEXT FROM SCREEN]\n{text[:8000]}\n"
        "Use the OCR text above when quoting exact strings the user is asking "
        "about. The screenshot may be blurry; OCR is more reliable for fine print."
    )
