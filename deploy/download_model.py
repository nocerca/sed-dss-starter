"""One explicit online preparation step; no letters are accessible here."""
from huggingface_hub import snapshot_download

if __name__ == '__main__':
    snapshot_download(
        repo_id='Qwen/Qwen2.5-1.5B-Instruct',
        revision='989aa7980e4cf806f80c7fef2b1adb7bc71aa306',
        local_dir='/models/qwen',
        allow_patterns=['*.json', '*.safetensors', '*.txt', '*.jinja'],
    )
