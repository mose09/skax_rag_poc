"""
pattern_engine.py
패턴.md 기반 템플릿 엔진.

LLM 없이 패턴의 섹션 구조에 따라 추출된 텍스트를 매핑하여 산출물.md를 생성한다.
화면ID별 개별 파일로 출력하며, YAML 프론트매터로 메타데이터를 분리한다.

출력 형태:
  ---
  화면ID: UI-FUUAAA-010M
  화면명: 로그인
  업무Level1: 이용자관리
  ...
  ---
  ## 구성
  - [공동/금융인증서] 버튼
  ...
"""

import re
from dataclasses import dataclass, field
from pathlib import Path


# ─────────────────────────────────────────────
# 추출 텍스트 파싱
# ─────────────────────────────────────────────

def _extract_screen_id(text: str) -> str | None:
    match = re.search(r'(UI-[A-Z0-9]+-\d+[A-Z]*\d*)', text)
    return match.group(1) if match else None


def _group_slides_by_screen(content: str) -> tuple[dict[str, list[str]], list[str]]:
    """슬라이드를 화면ID별로 그룹핑. (screens, preamble) 반환."""
    slides = re.split(r'^### 슬라이드 \d+\s*$', content, flags=re.MULTILINE)
    slides = [s.strip() for s in slides if s.strip()]

    preamble = []
    screens: dict[str, list[str]] = {}
    current_id = None

    for slide in slides:
        sid = _extract_screen_id(slide)
        if sid:
            current_id = sid
        if current_id:
            screens.setdefault(current_id, []).append(slide)
        else:
            preamble.append(slide)

    return screens, preamble


# ─────────────────────────────────────────────
# 메타데이터 추출
# ─────────────────────────────────────────────

def _extract_meta(slides: list[str]) -> dict:
    """기본정보 테이블에서 메타데이터를 추출한다."""
    meta = {}
    for slide in slides:
        if '업무Level1' not in slide:
            continue
        for line in slide.splitlines():
            if ' | ' not in line or '---' in line:
                continue
            cells = [c.strip() for c in line.split(' | ')]
            for i in range(0, len(cells) - 1, 2):
                key, val = cells[i], cells[i + 1]
                if key and val and key not in meta:
                    meta[key] = val
        break  # 첫 번째 기본정보만 사용
    return meta


def _build_frontmatter(screen_id: str, meta: dict) -> str:
    """YAML 프론트매터 생성."""
    lines = ["---"]
    lines.append(f"화면ID: {screen_id}")
    lines.append(f"화면명: {meta.get('화면명', '')}")
    lines.append(f"업무Level1: {meta.get('업무Level1', '')}")
    lines.append(f"업무Level2: {meta.get('업무Level2', '')}")
    lines.append(f"사용자: {meta.get('사용자', '')}")
    lines.append(f"개선유형: {meta.get('개선유형', '')}")
    lines.append(f"작성일: {meta.get('작성일', '')}")
    lines.append(f"작성자: {meta.get('작성자', '')}")
    desc = meta.get('설명', '')
    lines.append(f"설명: {desc}")
    lines.append("---")
    return "\n".join(lines)


# ─────────────────────────────────────────────
# 노이즈 정제
# ─────────────────────────────────────────────

_NOISE_PATTERNS = [
    r'^\*{2,}$',
    r'^\d+$',
    r'^[\s|]+$',
    r'^다음\s*페이지에?\s*계속',
    r'^레이아웃\s*\|[\s|]*$',
    r'^\d+\.\d+\.\d+\.?\s*\[',       # 1.1.4. [UI-xxx] 참조 라인
    r'^나\.\s*화면\s*입출력',
    r'^다\.\s*이벤트',
]


def _is_noise(line: str) -> bool:
    s = line.strip()
    if not s:
        return False
    return any(re.match(p, s) for p in _NOISE_PATTERNS)


def _clean_table_row(line: str) -> str:
    """테이블 행 후행 빈 셀 제거."""
    parts = line.split(' | ')
    while parts and not parts[-1].strip():
        parts.pop()
    return ' | '.join(parts)


# ─────────────────────────────────────────────
# 블록 분류기: 슬라이드 → 섹션별 데이터
# ─────────────────────────────────────────────

@dataclass
class ScreenData:
    """한 화면의 섹션별 데이터."""
    screen_id: str = ""
    meta: dict = field(default_factory=dict)
    구성: list[str] = field(default_factory=list)
    처리절차: list[str] = field(default_factory=list)
    제약사항: list[str] = field(default_factory=list)
    기능정의: list[str] = field(default_factory=list)
    이벤트: list[str] = field(default_factory=list)
    개인정보: list[str] = field(default_factory=list)


def _parse_screen_slides(screen_id: str, slides: list[str]) -> ScreenData:
    """화면의 슬라이드들을 섹션별로 파싱한다."""
    data = ScreenData(screen_id=screen_id)
    data.meta = _extract_meta(slides)

    for slide in slides:
        lines = slide.splitlines()
        current_section = None

        for line in lines:
            s = line.strip()
            if not s or _is_noise(line):
                continue

            # 섹션 전환 감지 (어떤 current_section이든 전환 가능)
            if '업무Level1' in s and ' | ' in s:
                current_section = "skip_info"
                continue
            if s == '구성' or re.match(r'^가\.\s*레이아웃', s):
                current_section = "구성"
                continue
            if '처리절차 및 제약사항' in s or s == '처리절차':
                current_section = "처리절차_raw"
                continue
            if s.startswith('구분') and '항목 한글명' in s:
                current_section = "기능정의"
                data.기능정의.append(s)
                continue
            if s.startswith('구분') and '이벤트' in s and '처리 내용' in s:
                current_section = "이벤트"
                data.이벤트.append(s)
                continue
            if (s.startswith('개인정보 수집') or s.startswith('개인정보수집')
                    or s.startswith('[개인정보 수집') or s == '개인정보'):
                current_section = "개인정보"

            # [xxx] 영역/버튼 패턴이 있으면 구성으로 수집 (어떤 섹션이든)
            if re.search(r'\[.+\]\s*(영역|버튼)', s) and current_section not in ("기능정의", "이벤트"):
                data.구성.append(s)
                continue

            # 섹션별 데이터 수집
            if current_section == "skip_info":
                # 기본정보 테이블/구분선 스킵
                if ' | ' in s or '---' in s:
                    continue
                # 비테이블 라인이면 skip_info 해제 (다른 텍스트 블록 시작)
                current_section = None

            elif current_section == "구성":
                if re.match(r'^-+$', s):
                    continue
                data.구성.append(s)

            elif current_section == "처리절차_raw":
                # [처리절차]와 [제약사항] 분리
                text = s
                if '[처리절차]' in text or '[제약사항]' in text:
                    parts = re.split(r'\[제약사항\]', text)
                    proc = parts[0].replace('[처리절차]', '').strip()
                    if proc:
                        data.처리절차.append(proc)
                    if len(parts) > 1:
                        constraint = parts[1].strip()
                        if constraint and constraint != 'N/A':
                            data.제약사항.append(constraint)
                else:
                    if text:
                        data.처리절차.append(text)

            elif current_section == "기능정의":
                if ' | ' in s:
                    data.기능정의.append(s)

            elif current_section == "이벤트":
                if ' | ' in s:
                    data.이벤트.append(s)

            elif current_section == "개인정보":
                data.개인정보.append(s)

    return data


# ─────────────────────────────────────────────
# MD 렌더링
# ─────────────────────────────────────────────

def _render_구성(items: list[str]) -> list[str]:
    """구성 영역 → 리스트 형태."""
    md = ["## 구성", ""]
    seen = set()
    for item in items:
        clean = item.strip()
        if not clean or clean in seen:
            continue
        seen.add(clean)
        # [xxx] 영역/버튼 형태를 리스트로 변환
        parts = re.findall(r'\[([^\]]+)\]\s*(영역|버튼)?', clean)
        if parts:
            # 화면 설명 (첫 부분)
            desc = re.split(r'\[', clean)[0].strip()
            if desc and desc not in seen:
                seen.add(desc)
                md.append(desc)
            for name, suffix in parts:
                entry = f"- [{name}] {suffix}" if suffix else f"- [{name}]"
                if entry not in seen:
                    seen.add(entry)
                    md.append(entry)
        else:
            md.append(f"- {clean}")
    return md


def _render_처리절차(procs: list[str], constraints: list[str]) -> list[str]:
    """처리절차 + 제약사항 → 번호/리스트."""
    md = ["## 처리절차 및 제약사항", ""]

    if procs:
        md.append("### 처리절차")
        for i, proc in enumerate(procs):
            # 문장 단위로 분리
            sentences = re.split(r'(?<=다\.)\s+', proc)
            for sent in sentences:
                sent = sent.strip()
                if sent:
                    md.append(f"- {sent}")
        md.append("")

    if constraints:
        md.append("### 제약사항")
        for c in constraints:
            items = re.split(r'(?=※)', c)
            for item in items:
                item = item.strip()
                if item:
                    md.append(f"- {item}")
        md.append("")

    return md


def _render_table(title: str, rows: list[str], repeating: bool = True) -> list[str]:
    """테이블 섹션 렌더링. 헤더 중복 제거, 구분선 1회만."""
    if not rows:
        return []

    md = [f"## {title}", ""]

    header_row = None
    data_rows = []

    for row in rows:
        cleaned = _clean_table_row(row)
        if not cleaned:
            continue
        # --- 구분선은 스킵 (나중에 1회만 추가)
        if re.match(r'^[\s\-|]+$', cleaned) and '---' in cleaned:
            continue
        # 헤더 행 감지 (구분|항목 같은 패턴)
        if header_row is None and ' | ' in cleaned:
            header_row = cleaned
            continue
        data_rows.append(cleaned)

    if header_row:
        md.append(header_row)
        col_count = len(header_row.split(' | '))
        md.append(' | '.join(['---'] * col_count))

    for row in data_rows:
        md.append(row)

    return md


def _render_개인정보(items: list[str]) -> list[str]:
    """개인정보 수집 섹션."""
    if not items:
        return []

    md = ["## 개인정보 수집 동의", ""]
    seen = set()
    for item in items:
        s = item.strip()
        if s and s not in seen:
            seen.add(s)
            if s.startswith('■') or s.startswith('['):
                md.append(s)
            elif s.startswith('-') or s.startswith('·'):
                md.append(s)
            else:
                md.append(s)
    return md


def _render_screen(data: ScreenData) -> str:
    """한 화면의 전체 MD를 렌더링한다."""
    parts = []

    # 프론트매터
    parts.append(_build_frontmatter(data.screen_id, data.meta))
    parts.append("")

    # 제목
    screen_name = data.meta.get('화면명', data.screen_id)
    parts.append(f"# [{data.screen_id}] {screen_name}")
    parts.append("")

    # 구성
    if data.구성:
        parts.extend(_render_구성(data.구성))
        parts.append("")

    # 처리절차
    if data.처리절차 or data.제약사항:
        parts.extend(_render_처리절차(data.처리절차, data.제약사항))

    # 기능정의
    if data.기능정의:
        parts.extend(_render_table("화면 기능 정의", data.기능정의))
        parts.append("")

    # 이벤트
    if data.이벤트:
        parts.extend(_render_table("화면 이벤트 정의", data.이벤트))
        parts.append("")

    # 개인정보
    if data.개인정보:
        parts.extend(_render_개인정보(data.개인정보))
        parts.append("")

    return "\n".join(parts)


# ─────────────────────────────────────────────
# 메인 API
# ─────────────────────────────────────────────

def convert_with_pattern(
    pattern_text: str,
    extracted_content: str,
    doc_type: str = "ui_design",
) -> dict[str, str]:
    """
    패턴 구조에 따라 추출 텍스트를 화면ID별 개별 MD로 변환한다.

    Args:
        pattern_text:      패턴.md 내용
        extracted_content: extractor로 추출한 텍스트
        doc_type:          산출물 유형

    Returns:
        {화면ID: MD내용} 딕셔너리
    """
    screens, preamble = _group_slides_by_screen(extracted_content)
    results: dict[str, str] = {}

    # 프리앰블 (표지/목차)
    if preamble:
        preamble_lines = ["---", "type: 표지", "---", "", "# 화면설계서", ""]
        for slide in preamble:
            for line in slide.splitlines():
                s = line.strip()
                if s and not _is_noise(line):
                    if ' | ' in s:
                        preamble_lines.append(_clean_table_row(s))
                    else:
                        preamble_lines.append(s)
        results["_index"] = "\n".join(preamble_lines)

    # 화면ID별 처리
    for screen_id, slide_texts in screens.items():
        data = _parse_screen_slides(screen_id, slide_texts)
        md = _render_screen(data)
        results[screen_id] = md

    return results
