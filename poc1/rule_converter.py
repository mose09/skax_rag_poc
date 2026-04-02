"""
rule_converter.py
규칙 기반 MD 변환기. LLM 없이 extractor 출력을 구조화된 Markdown으로 변환한다.

산출물 유형별 변환 규칙:
  - ui_design (pptx): 슬라이드 → 화면ID별 그룹핑 → 섹션 분류
  - program_design (docx): 헤딩/테이블 기반 구조화
  - menu (xlsx): 시트별 테이블 포맷팅
"""

import re
from typing import Optional


# ─────────────────────────────────────────────
# 공통 유틸리티
# ─────────────────────────────────────────────

def _clean_empty_columns(line: str) -> str:
    """테이블 행에서 후행 빈 셀을 제거한다."""
    parts = line.split(" | ")
    # 뒤에서부터 빈 셀 제거
    while parts and not parts[-1].strip():
        parts.pop()
    return " | ".join(parts) if parts else ""


def _is_table_separator(line: str) -> bool:
    """MD 테이블 구분선(--- | --- | ...)인지 확인."""
    return bool(re.match(r'^[\s\-|]+$', line)) and '---' in line


def _is_table_row(line: str) -> bool:
    """테이블 행인지 확인 (| 포함)."""
    return ' | ' in line


def _ensure_table_separator(lines: list[str]) -> list[str]:
    """테이블 헤더 뒤에 구분선이 없으면 추가한다."""
    result = []
    i = 0
    while i < len(lines):
        result.append(lines[i])
        if _is_table_row(lines[i]) and not _is_table_separator(lines[i]):
            # 다음 줄이 구분선이 아니고 테이블 행이면, 이게 헤더일 수 있음
            # 하지만 이미 구분선이 있으면 스킵
            if i + 1 < len(lines) and _is_table_separator(lines[i + 1]):
                pass  # 이미 있음
        i += 1
    return result


def _remove_noise_lines(lines: list[str]) -> list[str]:
    """의미 없는 노이즈 라인 제거 (숫자만, *** 등)."""
    noise_patterns = [
        r'^\*{2,}$',           # *** 등
        r'^\d+$',              # 숫자만
        r'^[\s|]+$',           # 빈 테이블 행
    ]
    result = []
    for line in lines:
        stripped = line.strip()
        if not stripped:
            result.append(line)
            continue
        is_noise = any(re.match(p, stripped) for p in noise_patterns)
        if not is_noise:
            result.append(line)
    return result


# ─────────────────────────────────────────────
# UI 설계서 (pptx) 변환
# ─────────────────────────────────────────────

# 슬라이드 내 섹션을 감지하는 키워드
_UI_SECTION_KEYWORDS = {
    "구성": "구성",
    "처리절차 및 제약사항": "처리절차 및 제약사항",
    "처리절차": "처리절차 및 제약사항",
    "제약사항": "처리절차 및 제약사항",
    "레이아웃": "기본정보",  # "레이아웃" 단독 줄은 기본정보에 포함
}

_UI_SUBSECTION_MARKERS = {
    "가. 레이아웃": "레이아웃",
    "나. 화면 입출력 내용": "화면 기능 정의",
    "다. 이벤트": "화면 이벤트 정의",
}


def _extract_screen_id(text: str) -> Optional[str]:
    """텍스트에서 화면ID를 추출한다 (예: UI-FUUAAA-040M)."""
    match = re.search(r'(UI-[A-Z0-9]+-\d+[A-Z]*\d*)', text)
    return match.group(1) if match else None


def _parse_info_table(lines: list[str]) -> dict:
    """기본정보 테이블에서 키-값을 추출한다."""
    info = {}
    for line in lines:
        if not _is_table_row(line) or _is_table_separator(line):
            continue
        cells = [c.strip() for c in line.split(' | ')]
        # 키-값 쌍으로 파싱 (2열씩)
        for i in range(0, len(cells) - 1, 2):
            key = cells[i]
            val = cells[i + 1] if i + 1 < len(cells) else ""
            if key:
                info[key] = val
    return info


def _group_slides_by_screen(content: str) -> dict[str, list[str]]:
    """슬라이드를 화면ID별로 그룹핑한다."""
    slides = re.split(r'^### 슬라이드 \d+\s*$', content, flags=re.MULTILINE)
    slides = [s.strip() for s in slides if s.strip()]

    screens: dict[str, list[str]] = {}
    current_id = "unknown"

    for slide_text in slides:
        screen_id = _extract_screen_id(slide_text)
        if screen_id:
            current_id = screen_id

        if current_id not in screens:
            screens[current_id] = []
        screens[current_id].append(slide_text)

    return screens


def _classify_slide_content(slide_text: str) -> dict[str, list[str]]:
    """슬라이드 내용을 섹션별로 분류한다."""
    sections: dict[str, list[str]] = {
        "기본정보": [],
        "레이아웃_요소": [],
        "구성": [],
        "처리절차 및 제약사항": [],
        "화면 기능 정의": [],
        "화면 이벤트 정의": [],
        "기타": [],
    }

    lines = slide_text.splitlines()
    current_section = "기본정보"
    info_table_done = False

    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue

        # 서브섹션 마커 감지 (가. 레이아웃, 나. 화면 입출력...)
        marker_found = False
        for marker, section_name in _UI_SUBSECTION_MARKERS.items():
            if stripped.startswith(marker):
                current_section = section_name
                marker_found = True
                break

        if marker_found:
            continue

        # 섹션 키워드 감지
        for keyword, section_name in _UI_SECTION_KEYWORDS.items():
            if stripped == keyword:
                current_section = section_name
                marker_found = True
                break

        if marker_found:
            continue

        # 화면ID 참조 라인 스킵 (예: "1.1.4. [UI-FUUAAA-040M] 회원가입")
        if re.match(r'^\d+\.\d+\.\d+\.?\s*\[', stripped):
            continue

        # 기본정보 테이블 감지 (업무Level1로 시작하는 테이블)
        if '업무Level1' in stripped and _is_table_row(stripped):
            current_section = "기본정보"
            info_table_done = False

        # 기능정의 테이블 감지
        if stripped.startswith('구분') and '항목 한글명' in stripped:
            current_section = "화면 기능 정의"

        # 이벤트 테이블 감지
        if stripped.startswith('구분') and '이벤트' in stripped and '처리 내용' in stripped:
            current_section = "화면 이벤트 정의"

        # 기본정보 테이블이 끝나면 (테이블 아닌 줄이 나오면) 레이아웃 요소로 전환
        if current_section == "기본정보":
            if _is_table_row(stripped) or _is_table_separator(stripped):
                info_table_done = True
            elif info_table_done and not _is_table_row(stripped):
                current_section = "레이아웃_요소"

        # sections에 없는 키면 기타로 분류
        if current_section not in sections:
            current_section = "기타"

        sections[current_section].append(line)

    return sections


def convert_ui_design(content: str) -> str:
    """UI설계서(pptx) 추출 텍스트를 규칙 기반으로 MD 변환한다."""
    screens = _group_slides_by_screen(content)
    output_parts = []

    for screen_id, slide_texts in screens.items():
        # 모든 슬라이드의 섹션을 병합
        merged: dict[str, list[str]] = {}
        for slide_text in slide_texts:
            classified = _classify_slide_content(slide_text)
            for section, lines in classified.items():
                if section not in merged:
                    merged[section] = []
                merged[section].extend(lines)

        # 기본정보에서 메타 추출
        info = _parse_info_table(merged.get("기본정보", []))
        screen_name = info.get("화면명", screen_id)

        md = []
        md.append(f"# [{screen_id}] {screen_name}")
        md.append("")

        # 기본정보 테이블
        if merged.get("기본정보"):
            md.append("## 기본 정보")
            info_lines = _remove_noise_lines(merged["기본정보"])
            # 첫 번째 테이블만 (기본정보 테이블)
            for line in info_lines:
                cleaned = _clean_empty_columns(line)
                if cleaned:
                    md.append(cleaned)
            md.append("")
            md.append("---")
            md.append("")

        # 레이아웃 요소 (개인정보 동의 등 텍스트 블록)
        layout_lines = _remove_noise_lines(merged.get("레이아웃_요소", []))
        if layout_lines:
            # 개인정보 수집 동의 블록 감지
            privacy_block = []
            other_block = []
            in_privacy = False
            for line in layout_lines:
                stripped = line.strip()
                if '개인정보 수집' in stripped or '개인정보수집' in stripped:
                    in_privacy = True
                if in_privacy:
                    privacy_block.append(line)
                else:
                    other_block.append(line)

            if privacy_block:
                md.append("## 개인정보수집 동의")
                for line in privacy_block:
                    stripped = line.strip()
                    if stripped:
                        md.append(stripped)
                md.append("")
                md.append("---")
                md.append("")

        # 구성
        if merged.get("구성"):
            md.append("## 구성")
            for line in _remove_noise_lines(merged["구성"]):
                stripped = line.strip()
                if stripped and not _is_table_separator(stripped):
                    md.append(stripped)
            md.append("")
            md.append("---")
            md.append("")

        # 처리절차 및 제약사항
        proc_lines = merged.get("처리절차 및 제약사항", [])
        if proc_lines:
            md.append("## 처리절차 및 제약사항")
            text = " ".join(l.strip() for l in proc_lines if l.strip())
            # [처리절차]와 [제약사항] 분리
            if '[처리절차]' in text:
                parts = text.split('[제약사항]')
                proc_part = parts[0].replace('[처리절차]', '').strip()
                md.append("[처리절차]")
                # 문장 단위로 분리
                sentences = re.split(r'(?<=다\.)\s+', proc_part)
                for s in sentences:
                    s = s.strip()
                    if s:
                        md.append(f"- {s}")
                md.append("")

                if len(parts) > 1:
                    constraint_part = parts[1].strip()
                    md.append("[제약사항]")
                    # ※로 시작하는 항목 분리
                    items = re.split(r'(?=※)', constraint_part)
                    for item in items:
                        item = item.strip()
                        if item:
                            md.append(f"- {item}")
                    md.append("")
            else:
                for line in _remove_noise_lines(proc_lines):
                    if line.strip():
                        md.append(line.strip())
                md.append("")
            md.append("---")
            md.append("")

        # 화면 기능 정의
        func_lines = merged.get("화면 기능 정의", [])
        if func_lines:
            md.append("## 화면 기능 정의")
            for line in _remove_noise_lines(func_lines):
                cleaned = _clean_empty_columns(line)
                if cleaned:
                    md.append(cleaned)
            md.append("")
            md.append("---")
            md.append("")

        # 화면 이벤트 정의
        event_lines = merged.get("화면 이벤트 정의", [])
        if event_lines:
            md.append("## 화면 이벤트 정의")
            for line in _remove_noise_lines(event_lines):
                cleaned = _clean_empty_columns(line)
                if cleaned:
                    md.append(cleaned)
            md.append("")

        output_parts.append("\n".join(md))

    return "\n\n".join(output_parts)


# ─────────────────────────────────────────────
# 프로그램 설계서 (docx) 변환
# ─────────────────────────────────────────────

def convert_program_design(content: str) -> str:
    """프로그램설계서(docx) 추출 텍스트를 규칙 기반으로 MD 변환한다."""
    lines = content.splitlines()
    md = ["# 프로그램 설계서", ""]
    current_section = None

    for line in lines:
        stripped = line.strip()
        if not stripped:
            md.append("")
            continue

        # 헤딩 라인은 그대로 유지
        if stripped.startswith('#'):
            md.append(stripped)
            current_section = stripped.lstrip('#').strip()
            continue

        # 테이블 행/구분선
        if _is_table_row(stripped) or _is_table_separator(stripped):
            md.append(_clean_empty_columns(stripped))
            continue

        # 일반 텍스트
        md.append(stripped)

    return "\n".join(md)


# ─────────────────────────────────────────────
# 메뉴목록 (xlsx) 변환
# ─────────────────────────────────────────────

def convert_menu(content: str) -> str:
    """메뉴목록(xlsx) 추출 텍스트를 규칙 기반으로 MD 변환한다."""
    lines = content.splitlines()
    md = []
    in_table = False
    header_written = False

    for i, line in enumerate(lines):
        stripped = line.strip()

        # 시트 헤더
        if stripped.startswith('### 시트:'):
            md.append("")
            md.append(stripped)
            md.append("")
            in_table = False
            header_written = False
            continue

        if not stripped:
            if in_table:
                in_table = False
                header_written = False
            md.append("")
            continue

        # 테이블 행
        if _is_table_row(stripped):
            cleaned = _clean_empty_columns(stripped)
            if not cleaned:
                continue

            if not in_table:
                in_table = True
                header_written = False

            md.append(cleaned)

            # 첫 번째 행 뒤에 구분선 추가
            if not header_written and not _is_table_separator(stripped):
                col_count = len(cleaned.split(' | '))
                # 다음 줄이 구분선이 아니면 추가
                next_line = lines[i + 1].strip() if i + 1 < len(lines) else ""
                if not _is_table_separator(next_line):
                    md.append(' | '.join(['---'] * col_count))
                header_written = True
            elif _is_table_separator(stripped):
                header_written = True

            continue

        # 일반 텍스트
        md.append(stripped)
        in_table = False
        header_written = False

    return "\n".join(md)


# ─────────────────────────────────────────────
# 통합 진입점
# ─────────────────────────────────────────────

CONVERTERS = {
    "ui_design": convert_ui_design,
    "program_design": convert_program_design,
    "menu": convert_menu,
}


def convert_by_rule(doc_type: str, content: str) -> str:
    """산출물 유형에 맞는 규칙 기반 변환을 수행한다."""
    converter = CONVERTERS.get(doc_type)
    if not converter:
        raise ValueError(f"지원하지 않는 산출물 유형: {doc_type}")
    return converter(content)
