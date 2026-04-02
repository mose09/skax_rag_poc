"""
analyzer.py
추출된 산출물 텍스트를 LLM API에 전송하여 MD 패턴 템플릿을 생성한다.
"""

from poc1.llm_client import LLMProvider, call_llm

# 산출물 유형별 한국어 명칭
DOC_TYPE_LABELS = {
    "ui_design": "화면설계서",
    "program_design": "프로그램설계서",
    "menu": "메뉴목록",
}

SYSTEM_PROMPT = """당신은 IT 프로젝트 산출물 분석 전문가입니다.
주어진 산출물 샘플을 분석하여 재사용 가능한 Markdown 템플릿 패턴을 만드는 역할을 합니다.

규칙:
- 실제 값이 들어갈 자리는 {변수명} 형식으로 표시하세요.
- 반복되는 행/항목은 <!-- 반복 시작 --> ... <!-- 반복 끝 --> 주석으로 표시하세요.
- 필수 항목과 선택 항목은 주석으로 구분하세요 (<!-- 필수 --> / <!-- 선택 -->).
- Markdown 코드 블록(```) 없이 순수 Markdown만 출력하세요.
- LLM이 이 템플릿을 보고 다른 문서를 변환하기 쉽도록 명확하게 작성하세요."""


def build_analysis_prompt(doc_type: str, content: str, file_name: str = "") -> str:
    label = DOC_TYPE_LABELS.get(doc_type, doc_type)
    return f"""다음은 {label} 샘플 파일{f' ({file_name})' if file_name else ''}에서 추출한 내용입니다.

<sample_content>
{content}
</sample_content>

위 샘플을 분석하여 다음을 수행해주세요:

1. 이 {label}의 구조적 패턴 파악 (어떤 섹션, 필드, 반복 구조가 있는지)
2. 동일 형식의 다른 문서를 Markdown으로 변환할 수 있는 **MD 템플릿 패턴** 생성
3. 각 필드에 대한 간략한 설명 주석 포함

MD 템플릿 패턴만 출력하세요."""


def build_conversion_prompt(doc_type: str, content: str, pattern: str, file_name: str = "") -> str:
    label = DOC_TYPE_LABELS.get(doc_type, doc_type)
    return f"""다음은 {label} 파일{f' ({file_name})' if file_name else ''}에서 추출한 내용입니다.

<document_content>
{content}
</document_content>

다음 MD 템플릿 패턴을 참고하여 위 내용을 Markdown으로 변환해주세요:

<md_pattern>
{pattern}
</md_pattern>

변환 규칙:
- 패턴의 {{변수명}}을 실제 값으로 채워주세요.
- 반복 구조는 실제 데이터만큼 반복해주세요.
- 내용이 없는 선택 항목은 제외해도 됩니다.
- 순수 Markdown만 출력하세요."""


def analyze_pattern(
    doc_type: str,
    content: str,
    file_name: str = "",
    provider: LLMProvider = LLMProvider.AZURE_OPENAI,
    model: str | None = None,
    max_tokens: int = 4096,
) -> str:
    """
    샘플 산출물 내용을 분석하여 MD 패턴 템플릿을 반환한다.

    Args:
        doc_type: 산출물 유형 (ui_design / program_design / menu)
        content:  추출된 문서 텍스트
        file_name: 원본 파일명 (로깅용)
        provider: LLM 프로바이더
        model:    사용할 모델 (None이면 프로바이더 기본값)
        max_tokens: 최대 토큰 수

    Returns:
        MD 패턴 템플릿 문자열
    """
    return call_llm(
        provider=provider,
        system=SYSTEM_PROMPT,
        user_message=build_analysis_prompt(doc_type, content, file_name),
        model=model,
        max_tokens=max_tokens,
    )


def convert_to_md(
    doc_type: str,
    content: str,
    pattern: str,
    file_name: str = "",
    provider: LLMProvider = LLMProvider.AZURE_OPENAI,
    model: str | None = None,
    max_tokens: int = 8192,
) -> str:
    """
    패턴을 기반으로 실제 문서 내용을 MD로 변환한다.

    Args:
        doc_type:  산출물 유형
        content:   추출된 문서 텍스트
        pattern:   analyze_pattern()으로 생성한 MD 패턴
        file_name: 원본 파일명
        provider:  LLM 프로바이더
        model:     사용할 모델 (None이면 프로바이더 기본값)
        max_tokens: 최대 토큰 수

    Returns:
        변환된 Markdown 문자열
    """
    return call_llm(
        provider=provider,
        system=SYSTEM_PROMPT,
        user_message=build_conversion_prompt(doc_type, content, pattern, file_name),
        model=model,
        max_tokens=max_tokens,
    )


# ─────────────────────────────────────────────
# 하이브리드 모드: LLM 리뷰(보정)
# ─────────────────────────────────────────────

REVIEW_SYSTEM_PROMPT = """당신은 IT 프로젝트 산출물 Markdown 문서 검토 전문가입니다.
규칙 기반으로 자동 변환된 Markdown 문서를 검토하고 보정하는 역할을 합니다.

핵심 원칙:
- 원본 데이터의 모든 내용을 빠짐없이 유지하세요. 절대로 요약하거나 생략하지 마세요.
- 테이블의 모든 행, 모든 텍스트를 그대로 출력하세요.

보정 규칙:
- 섹션 구조가 올바른지 확인하고, 잘못된 섹션 분류는 수정하세요.
- 반복되는 행/항목에 <!-- 반복 시작 --> ... <!-- 반복 끝 --> 주석을 추가하세요.
- 필수/선택 항목에 <!-- 필수 --> / <!-- 선택 --> 주석을 추가하세요.
- 테이블 포맷이 깨진 부분은 수정하세요.
- 의미 없는 노이즈(빈 행, 불필요한 기호)가 남아있으면 제거하세요.
- 순수 Markdown만 출력하세요 (코드 블록 없이).
- 입력된 내용 전체를 보정하여 출력하세요. 일부만 출력하지 마세요."""


def build_review_prompt(doc_type: str, rule_converted_md: str, file_name: str = "") -> str:
    label = DOC_TYPE_LABELS.get(doc_type, doc_type)
    return f"""다음은 {label} 파일{f' ({file_name})' if file_name else ''}을 규칙 기반으로 자동 변환한 Markdown입니다.

<auto_converted_md>
{rule_converted_md}
</auto_converted_md>

위 문서를 검토하고 다음을 보정해주세요:

1. 섹션 구조가 올바른지 확인 (기본정보, 구성, 처리절차, 기능정의, 이벤트 등)
2. 반복 구조에 <!-- 반복 시작/끝 --> 주석 추가
3. 필수/선택 섹션에 <!-- 필수/선택 --> 주석 추가
4. 테이블 포맷 보정
5. 노이즈 제거

보정된 Markdown만 출력하세요."""


def _split_md_by_screens(md_text: str) -> list[str]:
    """MD 텍스트를 # [화면ID] 단위로 분할한다."""
    import re
    parts = re.split(r'(?=^# \[)', md_text, flags=re.MULTILINE)
    return [p.strip() for p in parts if p.strip()]


def _estimate_tokens(text: str) -> int:
    """한글 텍스트 토큰 수를 추정한다 (대략 1글자 ≈ 1.5~2 토큰)."""
    return int(len(text) * 1.8)


# 시스템 프롬프트 + 사용자 프롬프트 오버헤드 토큰
_PROMPT_OVERHEAD_TOKENS = 500
# LLM 컨텍스트 한도 (여유분 포함)
_MAX_CONTEXT_TOKENS = 110_000


def review_md(
    doc_type: str,
    rule_converted_md: str,
    file_name: str = "",
    provider: LLMProvider = LLMProvider.AZURE_OPENAI,
    model: str | None = None,
    max_tokens: int = 8192,
) -> str:
    """
    규칙 기반으로 변환된 MD를 LLM으로 리뷰/보정한다.
    대용량 문서는 화면ID 단위로 분할하여 청크별로 LLM 호출.

    Args:
        doc_type:          산출물 유형
        rule_converted_md: 규칙 기반 변환 결과 MD
        file_name:         원본 파일명
        provider:          LLM 프로바이더
        model:             사용할 모델
        max_tokens:        최대 출력 토큰 수

    Returns:
        보정된 Markdown 문자열
    """
    estimated = _estimate_tokens(rule_converted_md) + _PROMPT_OVERHEAD_TOKENS + max_tokens

    # 컨텍스트 내에 들어가면 한 번에 호출
    if estimated <= _MAX_CONTEXT_TOKENS:
        return call_llm(
            provider=provider,
            system=REVIEW_SYSTEM_PROMPT,
            user_message=build_review_prompt(doc_type, rule_converted_md, file_name),
            model=model,
            max_tokens=max_tokens,
        )

    # 대용량: 화면ID 단위로 분할 → 청크별 호출 → 병합
    screens = _split_md_by_screens(rule_converted_md)
    if not screens:
        screens = [rule_converted_md]

    # 청크 구성: 여러 화면을 묶되 토큰 한도 내로
    chunk_limit = _MAX_CONTEXT_TOKENS - _PROMPT_OVERHEAD_TOKENS - max_tokens
    chunks: list[str] = []
    current_chunk: list[str] = []
    current_tokens = 0

    for screen in screens:
        screen_tokens = _estimate_tokens(screen)
        if current_tokens + screen_tokens > chunk_limit and current_chunk:
            chunks.append("\n\n".join(current_chunk))
            current_chunk = []
            current_tokens = 0
        current_chunk.append(screen)
        current_tokens += screen_tokens

    if current_chunk:
        chunks.append("\n\n".join(current_chunk))

    # 청크별 LLM 호출
    reviewed_parts = []
    for i, chunk in enumerate(chunks, 1):
        chunk_label = f"{file_name} (청크 {i}/{len(chunks)})" if file_name else f"청크 {i}/{len(chunks)}"
        import sys
        print(f"    [청크 {i}/{len(chunks)}] {_estimate_tokens(chunk):,} 토큰 예상...", file=sys.stderr)

        reviewed = call_llm(
            provider=provider,
            system=REVIEW_SYSTEM_PROMPT,
            user_message=build_review_prompt(doc_type, chunk, chunk_label),
            model=model,
            max_tokens=max_tokens,
        )
        reviewed_parts.append(reviewed)

    return "\n\n".join(reviewed_parts)
