# coding=utf-8
"""
    @project: kline
    @Author：kline
    @file： install_model.py
    @date：2023/12/18 14:02
    @desc:
"""
import hashlib
import json
import os.path
from pathlib import Path
from shutil import copy2

from huggingface_hub import snapshot_download
from transformers import GPT2TokenizerFast
prefix_dir = "./model"
model_config = [
    {
        'download_params': {
            'cache_dir': os.path.join(prefix_dir, 'base/hub'),
            'pretrained_model_name_or_path': 'gpt2'
        },
        'download_function': GPT2TokenizerFast.from_pretrained
    },
    {
        'download_params': {
            'cache_dir': os.path.join(prefix_dir, 'base/hub'),
            'pretrained_model_name_or_path': 'gpt2-medium'
        },
        'download_function': GPT2TokenizerFast.from_pretrained
    },
    {
        'download_params': {
            'cache_dir': os.path.join(prefix_dir, 'base/hub'),
            'pretrained_model_name_or_path': 'gpt2-large'
        },
        'download_function': GPT2TokenizerFast.from_pretrained
    },
    {
        'download_params': {
            'cache_dir': os.path.join(prefix_dir, 'base/hub'),
            'pretrained_model_name_or_path': 'gpt2-xl'
        },
        'download_function': GPT2TokenizerFast.from_pretrained
    },
    {
        'download_params': {
            'cache_dir': os.path.join(prefix_dir, 'base/hub'),
            'pretrained_model_name_or_path': 'distilgpt2'
        },
        'download_function': GPT2TokenizerFast.from_pretrained
    },

]


def install_embedding():
    # Use the same upstream model through the official file API. Its tree
    # page is not a reliable manifest and silently omitted required files.
    target = Path(prefix_dir, "embedding", "shibing624_text2vec-base-chinese")
    files = (
        "README.md", "config.json", "modules.json", "sentence_bert_config.json",
        "special_tokens_map.json", "tokenizer_config.json", "vocab.txt",
        "1_Pooling/config.json", "model.safetensors",
    )
    snapshot = Path(snapshot_download(
        repo_id="shibing624/text2vec-base-chinese",
        revision="183bb99aa7af74355fb58d16edf8c13ae7c5433e",
        endpoint="https://huggingface.co",
        cache_dir=os.environ.get("KLINE_MODEL_DOWNLOAD_CACHE"),
        allow_patterns=list(files),
        max_workers=4,
    ))
    for name in files:
        if not (snapshot / name).stat().st_size:
            raise RuntimeError(f"Empty model artifact: {name}")
    with (snapshot / "config.json").open(encoding="utf-8") as f:
        if json.load(f).get("model_type") != "bert":
            raise RuntimeError("Missing or invalid embedding model type")
    with (snapshot / "model.safetensors").open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    if digest != "0c855515479137398ce4ea985628548d4e8ed8c5764656dac966d6a24f39e721":
        raise RuntimeError("Embedding weights failed SHA-256 verification")
    for name in files:
        result = target / name
        result.parent.mkdir(parents=True, exist_ok=True)
        copy2(snapshot / name, result)


def install():
    for model in model_config:
        print(json.dumps(model.get('download_params')))
        model.get('download_function')(**model.get('download_params'))
    install_embedding()


if __name__ == '__main__':
    install()