# Dependencies

候选需要：

- Python 3.9+
- PyYAML 6.0.2
- jsonschema 4.23.0

Python 仅为 Skill-local helper。候选不要求 wheel、dedicated venv、editable install、独立 daemon 或网络服务。

运行 `python3 scripts/aipe_vnext.py preflight` 检查环境。缺失依赖时 fail closed；安装行为必须由 Human 明确授权。
