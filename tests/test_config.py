from openkb.config import DEFAULT_CONFIG, load_config, normalize_model, save_config


def test_normalize_model_ollama_to_chat():
    # litellm's ollama/ provider drops native tool_calls + thinking; ollama_chat/
    # uses /api/chat and handles both.
    assert normalize_model("ollama/qwen3.6") == "ollama_chat/qwen3.6"
    assert normalize_model("ollama/gemma4:12b") == "ollama_chat/gemma4:12b"


def test_normalize_model_passthrough():
    assert normalize_model("ollama_chat/qwen3.6") == "ollama_chat/qwen3.6"
    assert normalize_model("gpt-5.4-mini") == "gpt-5.4-mini"
    assert normalize_model("anthropic/claude-sonnet-4-6") == "anthropic/claude-sonnet-4-6"


def test_load_config_normalizes_ollama_model(tmp_path):
    config_path = tmp_path / "config.yaml"
    save_config(config_path, {"model": "ollama/qwen3.6"})
    loaded = load_config(config_path)
    assert loaded["model"] == "ollama_chat/qwen3.6"


def test_default_config_keys():
    assert "model" in DEFAULT_CONFIG
    assert "language" in DEFAULT_CONFIG
    assert "pageindex_threshold" in DEFAULT_CONFIG


def test_default_config_values():
    assert DEFAULT_CONFIG["model"] == "gpt-5.4-mini"
    assert DEFAULT_CONFIG["language"] == "en"
    assert DEFAULT_CONFIG["pageindex_threshold"] == 20


def test_load_missing_file_returns_defaults(tmp_path):
    missing = tmp_path / "nonexistent" / "config.yaml"
    config = load_config(missing)
    assert config == DEFAULT_CONFIG


def test_save_creates_parent_dirs(tmp_path):
    config_path = tmp_path / "nested" / "dir" / "config.yaml"
    save_config(config_path, DEFAULT_CONFIG)
    assert config_path.exists()


def test_save_load_roundtrip(tmp_path):
    config_path = tmp_path / "config.yaml"
    custom = {"model": "gpt-3.5-turbo", "language": "fr"}
    save_config(config_path, custom)
    loaded = load_config(config_path)
    # Custom values override defaults
    assert loaded["model"] == "gpt-3.5-turbo"
    assert loaded["language"] == "fr"
    # Defaults fill in missing keys
    assert loaded["pageindex_threshold"] == DEFAULT_CONFIG["pageindex_threshold"]


def test_load_overrides_defaults(tmp_path):
    config_path = tmp_path / "config.yaml"
    save_config(config_path, {"model": "claude-3", "pageindex_threshold": 100})
    loaded = load_config(config_path)
    assert loaded["model"] == "claude-3"
    assert loaded["pageindex_threshold"] == 100
    # Non-overridden defaults still present
    assert loaded["language"] == "en"
