"""
llm_client.py
LLM 프로바이더 추상화 모듈.

지원 프로바이더:
  - anthropic:     Claude API (퍼블릭)
  - azure_openai:  Azure OpenAI (퍼블릭/폐쇄망)
  - ollama:        Ollama 로컬 모델 (폐쇄망, llama3, gemma2 등)
  - vllm:          vLLM 서버 (폐쇄망, OpenAI 호환 API)
  - openai_compat: 기타 OpenAI 호환 서버 (폐쇄망, LiteLLM, LocalAI, TGI 등)
"""

import os
from dataclasses import dataclass, field
from enum import Enum


class LLMProvider(str, Enum):
    ANTHROPIC = "anthropic"
    AZURE_OPENAI = "azure_openai"
    OLLAMA = "ollama"
    VLLM = "vllm"
    OPENAI_COMPAT = "openai_compat"


# ─────────────────────────────────────────────
# 토큰 사용량 추적
# ─────────────────────────────────────────────

@dataclass
class TokenUsage:
    input_tokens: int = 0
    output_tokens: int = 0

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens


@dataclass
class TokenTracker:
    """세션 내 LLM 토큰 사용량을 누적 추적한다."""
    calls: int = 0
    total_input: int = 0
    total_output: int = 0
    history: list = field(default_factory=list)

    @property
    def total_tokens(self) -> int:
        return self.total_input + self.total_output

    def record(self, usage: TokenUsage, label: str = ""):
        self.calls += 1
        self.total_input += usage.input_tokens
        self.total_output += usage.output_tokens
        self.history.append({
            "call": self.calls,
            "label": label,
            "input": usage.input_tokens,
            "output": usage.output_tokens,
            "total": usage.total_tokens,
        })

    def reset(self):
        self.calls = 0
        self.total_input = 0
        self.total_output = 0
        self.history.clear()

    def summary(self) -> dict:
        return {
            "calls": self.calls,
            "total_input": self.total_input,
            "total_output": self.total_output,
            "total_tokens": self.total_tokens,
        }


# 글로벌 트래커 인스턴스
token_tracker = TokenTracker()


# ─────────────────────────────────────────────
# 프로바이더별 호출 함수
# ─────────────────────────────────────────────

def _call_anthropic(
    system: str,
    user_message: str,
    model: str,
    max_tokens: int,
) -> tuple[str, TokenUsage]:
    import anthropic

    client = anthropic.Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY"))
    message = client.messages.create(
        model=model,
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": user_message}],
    )
    usage = TokenUsage(
        input_tokens=message.usage.input_tokens,
        output_tokens=message.usage.output_tokens,
    )
    return message.content[0].text, usage


def _call_azure_openai(
    system: str,
    user_message: str,
    model: str,
    max_tokens: int,
) -> tuple[str, TokenUsage]:
    from openai import AzureOpenAI

    client = AzureOpenAI(
        azure_endpoint=os.environ["AOAI_ENDPOINT"],
        api_key=os.environ["AOAI_API_KEY"],
        api_version=os.environ.get("AOAI_API_VERSION", "2024-10-21"),
    )
    deployment = model or os.environ.get("AOAI_DEPLOY_GPT4O", "gpt-4o")
    response = client.chat.completions.create(
        model=deployment,
        max_tokens=max_tokens,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user_message},
        ],
    )
    usage = TokenUsage()
    if response.usage:
        usage.input_tokens = response.usage.prompt_tokens
        usage.output_tokens = response.usage.completion_tokens
    return response.choices[0].message.content, usage


def _call_openai_compatible(
    system: str,
    user_message: str,
    model: str,
    max_tokens: int,
    base_url: str,
    api_key: str = "not-needed",
) -> tuple[str, TokenUsage]:
    """OpenAI 호환 API 호출 (Ollama, vLLM, LocalAI, LiteLLM, TGI 등)."""
    from openai import OpenAI

    client = OpenAI(base_url=base_url, api_key=api_key)
    response = client.chat.completions.create(
        model=model,
        max_tokens=max_tokens,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user_message},
        ],
    )
    usage = TokenUsage()
    if response.usage:
        usage.input_tokens = response.usage.prompt_tokens
        usage.output_tokens = response.usage.completion_tokens
    return response.choices[0].message.content, usage


def _call_ollama(
    system: str,
    user_message: str,
    model: str,
    max_tokens: int,
) -> tuple[str, TokenUsage]:
    base_url = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434/v1")
    return _call_openai_compatible(
        system, user_message, model, max_tokens,
        base_url=base_url, api_key="ollama",
    )


def _call_vllm(
    system: str,
    user_message: str,
    model: str,
    max_tokens: int,
) -> tuple[str, TokenUsage]:
    base_url = os.environ.get("VLLM_BASE_URL", "http://localhost:8000/v1")
    api_key = os.environ.get("VLLM_API_KEY", "not-needed")
    return _call_openai_compatible(
        system, user_message, model, max_tokens,
        base_url=base_url, api_key=api_key,
    )


def _call_openai_compat(
    system: str,
    user_message: str,
    model: str,
    max_tokens: int,
) -> tuple[str, TokenUsage]:
    base_url = os.environ.get("COMPAT_BASE_URL", "http://localhost:8000/v1")
    api_key = os.environ.get("COMPAT_API_KEY", "not-needed")
    return _call_openai_compatible(
        system, user_message, model, max_tokens,
        base_url=base_url, api_key=api_key,
    )


# 프로바이더별 기본 모델명
DEFAULT_MODELS = {
    LLMProvider.ANTHROPIC: "claude-sonnet-4-6",
    LLMProvider.AZURE_OPENAI: "gpt-4o",
    LLMProvider.OLLAMA: "llama3",
    LLMProvider.VLLM: "default",
    LLMProvider.OPENAI_COMPAT: "default",
}

# 프로바이더별 호출 함수
_CALLERS = {
    LLMProvider.ANTHROPIC: _call_anthropic,
    LLMProvider.AZURE_OPENAI: _call_azure_openai,
    LLMProvider.OLLAMA: _call_ollama,
    LLMProvider.VLLM: _call_vllm,
    LLMProvider.OPENAI_COMPAT: _call_openai_compat,
}


def get_default_model(provider: LLMProvider) -> str:
    return DEFAULT_MODELS[provider]


def check_api_key(provider: LLMProvider) -> tuple[bool, str]:
    """API 키/엔드포인트 설정 여부를 확인한다. (ok, error_message) 반환."""
    if provider == LLMProvider.ANTHROPIC:
        if not os.environ.get("ANTHROPIC_API_KEY"):
            return False, "ANTHROPIC_API_KEY가 설정되지 않았습니다. .env 파일을 확인하세요."

    elif provider == LLMProvider.AZURE_OPENAI:
        missing = []
        if not os.environ.get("AOAI_ENDPOINT"):
            missing.append("AOAI_ENDPOINT")
        if not os.environ.get("AOAI_API_KEY"):
            missing.append("AOAI_API_KEY")
        if missing:
            return False, f"{', '.join(missing)}가 설정되지 않았습니다. .env 파일을 확인하세요."

    elif provider == LLMProvider.OLLAMA:
        pass

    elif provider == LLMProvider.VLLM:
        if not os.environ.get("VLLM_BASE_URL"):
            return False, "VLLM_BASE_URL이 설정되지 않았습니다. .env 파일을 확인하세요."

    elif provider == LLMProvider.OPENAI_COMPAT:
        if not os.environ.get("COMPAT_BASE_URL"):
            return False, "COMPAT_BASE_URL이 설정되지 않았습니다. .env 파일을 확인하세요."

    return True, ""


def call_llm(
    provider: LLMProvider,
    system: str,
    user_message: str,
    model: str | None = None,
    max_tokens: int = 4096,
) -> str:
    """
    프로바이더에 따라 적절한 LLM API를 호출하고, 토큰 사용량을 자동 추적한다.

    Args:
        provider:     LLM 프로바이더
        system:       시스템 프롬프트
        user_message: 사용자 메시지
        model:        모델명 (None이면 프로바이더 기본값 사용)
        max_tokens:   최대 토큰 수

    Returns:
        LLM 응답 텍스트
    """
    resolved_model = model or get_default_model(provider)
    caller = _CALLERS.get(provider)
    if not caller:
        raise ValueError(f"지원하지 않는 프로바이더: {provider}")

    text, usage = caller(system, user_message, resolved_model, max_tokens)
    token_tracker.record(usage, label=f"{provider.value}/{resolved_model}")
    return text
