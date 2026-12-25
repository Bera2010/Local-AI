# Starts Open WebUI strictly on drive E: (127.0.0.1:3000)
# Pre-wired to existing local Strata (127.0.0.1:8190/v1) and ComfyUI (127.0.0.1:8188).
param(
    [int]$Port = 3000
)
$ErrorActionPreference = "Stop"

$OwVenv = "E:\Local-AI\runtimes\open-webui\.venv"
$OwExe = Join-Path $OwVenv "Scripts\open-webui.exe"
$DataDir = "E:\Local-AI\data\open-webui"
$TempDir = "E:\Local-AI\data\temp\open_webui"
$HfDir = Join-Path $DataDir "hf_cache"

if (-not (Test-Path $OwExe)) {
    throw "open-webui.exe not found at $OwExe"
}

New-Item -ItemType Directory -Force -Path $DataDir, $TempDir, $HfDir | Out-Null

# Keep 100% of storage, caches, secret key, and temp on E:
Set-Location $DataDir
$env:DATA_DIR = $DataDir
$env:HF_HOME = $HfDir
$env:SENTENCE_TRANSFORMERS_HOME = Join-Path $DataDir "st_cache"
$env:TIKTOKEN_CACHE_DIR = Join-Path $DataDir "tiktoken_cache"
$env:TEMP = $TempDir
$env:TMP = $TempDir
$env:PYTHONPATH = "E:\Local-AI\scripts\ow_hooks"
$env:ANONYMIZED_TELEMETRY = "false"
$env:SCARF_NO_ANALYTICS = "true"
$env:DO_NOT_TRACK = "true"
$env:CORS_ALLOW_ORIGIN = "http://127.0.0.1:$Port;https://bera.local;https://bera.local:8443;https://192.168.1.192;https://192.168.1.192:8443;https://localhost;https://localhost:8443;https://127.0.0.1;https://127.0.0.1:8443"

# Pre-connect to existing Strata (Qwen4-35B-A3B UD-IQ4_XS) & ComfyUI (Qwen-Image 2.1 Turbo)
$env:ENABLE_OLLAMA_API = "false"
$env:ENABLE_OPENAI_API = "true"
$env:OPENAI_API_BASE_URL = "http://127.0.0.1:8190/v1"
$env:OPENAI_API_KEY = "local"

$env:ENABLE_IMAGE_GENERATION = "true"
$env:ENABLE_IMAGE_EDIT = "true"
$env:IMAGE_GENERATION_ENGINE = "comfyui"
$env:IMAGE_EDIT_ENGINE = "comfyui"
$env:COMFYUI_BASE_URL = "http://127.0.0.1:8188"
$env:ENABLE_WEB_SEARCH = "true"
$env:WEB_SEARCH_ENGINE = "duckduckgo"
$env:WEB_SEARCH_RESULT_COUNT = "5"

# Keep STT (faster-whisper small int8) and embeddings strictly on CPU (0 VRAM) + drive E:
$env:DEVICE_TYPE = "cpu"
$env:WHISPER_MODEL = "small"
$env:WHISPER_COMPUTE_TYPE = "int8"
$env:WHISPER_MULTILINGUAL = "true"
$env:WHISPER_VAD_FILTER = "true"

# Hybrid Search (BM25 + Semantic) for accurate Excel/Word/PDF retrieval
$env:ENABLE_RAG_HYBRID_SEARCH = "true"

# Persistent Memory enabled by default for all users (auto background review every 8 turns)
$env:ENABLE_MEMORIES = "true"
$env:ENABLE_MEMORY_SYSTEM_CONTEXT = "true"
$env:ENABLE_MEMORY_BACKGROUND_REVIEW = "true"
$env:MEMORIES_REVIEW_INTERVAL_TURNS = "8"
$env:USER_PERMISSIONS_FEATURES_MEMORIES = "true"

# Auto-Compact & File upload guardrails (configured in webui.db: 16K threshold / 20K cap / 100 MB max file)
$env:FILE_MAX_SIZE = "100"
$env:FILE_MAX_COUNT = "10"
$env:DEFAULT_LOCALE = "vi-VN"

# Disable background LLM spam so single-GPU Strata stays responsive
$env:ENABLE_TITLE_GENERATION = "true"
$env:ENABLE_TAGS_GENERATION = "false"
$env:ENABLE_FOLLOW_UP_GENERATION = "false"
$env:ENABLE_AUTOCOMPLETE_GENERATION = "false"

Write-Host "Starting Open WebUI on http://127.0.0.1:$Port (DATA_DIR=$DataDir) ..." -ForegroundColor Cyan
& $OwExe serve --host 127.0.0.1 --port $Port
