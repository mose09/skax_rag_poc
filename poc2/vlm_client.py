"""
vlm_client.py
Vision Language Model 클라이언트.

슬라이드 이미지를 VLM에 보내서 UI 컴포넌트를 구조화된 데이터로 추출한다.

지원 프로바이더:
  - azure_openai: GPT-4o (퍼블릭, 멀티모달 지원)
  - ollama:       llava, llama3.2-vision 등 (폐쇄망)
  - vllm:         Qwen2.5-VL, InternVL 등 (폐쇄망)
  - openai_compat: 기타 OpenAI 호환 vision API
"""

import os
import base64
from pathlib import Path

from poc1.llm_client import (
    LLMProvider, TokenUsage, token_tracker,
    check_api_key, get_default_model,
)


# ─────────────────────────────────────────────
# VLM 프롬프트
# ─────────────────────────────────────────────

VLM_SYSTEM_PROMPT = """당신은 IT 시스템 화면설계서(UI Design Specification) 분석 전문가입니다.
주어진 화면설계서 슬라이드 이미지를 분석하여 UI 컴포넌트 정보를 구조화된 형태로 추출합니다.

출력 규칙:
- YAML 형식으로 출력하세요.
- 모든 텍스트는 이미지에서 읽은 그대로 한국어로 작성하세요.
- 이미지에 보이는 모든 UI 요소를 빠짐없이 추출하세요.
- 추측하지 말고, 보이는 것만 기록하세요."""

VLM_USER_PROMPT = """이 화면설계서 슬라이드 이미지를 분석하여 다음 정보를 YAML 형식으로 추출해주세요:

1. **화면정보**: 화면ID, 화면명, 업무분류, 사용자 유형
2. **UI 컴포넌트 목록**: 각 컴포넌트의 type(input/button/checkbox/radio/select/label/table/textarea), label, 필수여부, 영역명
3. **화면 구성**: 어떤 영역으로 구성되어 있는지 (상단/중단/하단, 좌측/우측 등)
4. **화면 흐름**: 사용자 액션 → 결과 흐름이 보이면 기술

YAML 형식 예시:
```yaml
화면정보:
  화면ID: UI-XXXXX-000M
  화면명: 화면이름
  업무분류: Level1 > Level2
  사용자: 조달업체/수요기관

UI컴포넌트:
  - type: input
    label: 아이디
    필수: true
    영역: 회원가입
  - type: button
    label: 중복확인
    영역: 회원가입

화면구성:
  - 영역: 개인정보수집 동의
    위치: 상단
  - 영역: 회원정보 입력
    위치: 중단

화면흐름:
  - 개인정보 동의 체크 → 회원정보 입력 → 저장
```

이미지에서 보이는 내용만 추출하세요."""


# ─────────────────────────────────────────────
# 이미지 인코딩
# ─────────────────────────────────────────────

def _encode_image(image_path: str) -> str:
    """이미지를 base64로 인코딩한다."""
    with open(image_path, "rb") as f:
        return base64.b64encode(f.read()).decode("utf-8")


def _get_mime_type(image_path: str) -> str:
    ext = Path(image_path).suffix.lower()
    return {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg"}.get(ext.lstrip('.'), "image/png")


# ─────────────────────────────────────────────
# VLM 호출 (프로바이더별)
# ─────────────────────────────────────────────

def _call_vlm_azure_openai(
    image_path: str,
    system: str,
    user_text: str,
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
    b64 = _encode_image(image_path)
    mime = _get_mime_type(image_path)

    response = client.chat.completions.create(
        model=deployment,
        max_tokens=max_tokens,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": [
                {"type": "text", "text": user_text},
                {"type": "image_url", "image_url": {
                    "url": f"data:{mime};base64,{b64}",
                }},
            ]},
        ],
    )
    usage = TokenUsage()
    if response.usage:
        usage.input_tokens = response.usage.prompt_tokens
        usage.output_tokens = response.usage.completion_tokens
    return response.choices[0].message.content, usage


def _call_vlm_openai_compatible(
    image_path: str,
    system: str,
    user_text: str,
    model: str,
    max_tokens: int,
    base_url: str,
    api_key: str = "not-needed",
) -> tuple[str, TokenUsage]:
    """OpenAI 호환 Vision API (Ollama, vLLM 등)."""
    from openai import OpenAI

    client = OpenAI(base_url=base_url, api_key=api_key)
    b64 = _encode_image(image_path)
    mime = _get_mime_type(image_path)

    response = client.chat.completions.create(
        model=model,
        max_tokens=max_tokens,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": [
                {"type": "text", "text": user_text},
                {"type": "image_url", "image_url": {
                    "url": f"data:{mime};base64,{b64}",
                }},
            ]},
        ],
    )
    usage = TokenUsage()
    if response.usage:
        usage.input_tokens = response.usage.prompt_tokens
        usage.output_tokens = response.usage.completion_tokens
    return response.choices[0].message.content, usage


# ─────────────────────────────────────────────
# VLM 기본 모델 (vision 지원 모델)
# ─────────────────────────────────────────────

VLM_DEFAULT_MODELS = {
    LLMProvider.AZURE_OPENAI: "gpt-4o",
    LLMProvider.OLLAMA: "llava",
    LLMProvider.VLLM: "Qwen2.5-VL-7B-Instruct",
    LLMProvider.OPENAI_COMPAT: "default",
}


def get_vlm_default_model(provider: LLMProvider) -> str:
    return VLM_DEFAULT_MODELS.get(provider, "default")


# ─────────────────────────────────────────────
# 통합 VLM 호출
# ─────────────────────────────────────────────

def call_vlm(
    provider: LLMProvider,
    image_path: str,
    system: str = VLM_SYSTEM_PROMPT,
    user_text: str = VLM_USER_PROMPT,
    model: str | None = None,
    max_tokens: int = 4096,
) -> str:
    """
    이미지를 VLM에 보내서 UI 컴포넌트 정보를 추출한다.

    Args:
        provider:   LLM 프로바이더
        image_path: 슬라이드 이미지 경로
        system:     시스템 프롬프트
        user_text:  사용자 프롬프트
        model:      모델명
        max_tokens: 최대 출력 토큰

    Returns:
        VLM 응답 텍스트 (YAML 형식)
    """
    resolved_model = model or get_vlm_default_model(provider)

    if provider == LLMProvider.AZURE_OPENAI:
        text, usage = _call_vlm_azure_openai(
            image_path, system, user_text, resolved_model, max_tokens,
        )
    elif provider == LLMProvider.OLLAMA:
        base_url = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434/v1")
        text, usage = _call_vlm_openai_compatible(
            image_path, system, user_text, resolved_model, max_tokens,
            base_url=base_url, api_key="ollama",
        )
    elif provider == LLMProvider.VLLM:
        base_url = os.environ.get("VLLM_BASE_URL", "http://localhost:8000/v1")
        api_key = os.environ.get("VLLM_API_KEY", "not-needed")
        text, usage = _call_vlm_openai_compatible(
            image_path, system, user_text, resolved_model, max_tokens,
            base_url=base_url, api_key=api_key,
        )
    elif provider == LLMProvider.OPENAI_COMPAT:
        base_url = os.environ.get("COMPAT_BASE_URL", "http://localhost:8000/v1")
        api_key = os.environ.get("COMPAT_API_KEY", "not-needed")
        text, usage = _call_vlm_openai_compatible(
            image_path, system, user_text, resolved_model, max_tokens,
            base_url=base_url, api_key=api_key,
        )
    else:
        raise ValueError(f"VLM을 지원하지 않는 프로바이더: {provider}")

    token_tracker.record(usage, label=f"vlm/{provider.value}/{resolved_model}")
    return text
