"""
cleaner.py
POC-2 산출물 MD의 노이즈를 정제한다.

정제 대상:
  1. 처리절차 섹션 - UI 캡처 텍스트(샘플 데이터, 필드 라벨, 테이블 행) 제거
  2. 개인정보 섹션 - 기능정의/이벤트 테이블이 잘못 포함된 경우 재배치
  3. VLM 데이터로 빈 섹션 보완
  4. 화면간 참조 링크 추출
"""

import re
from pathlib import Path


# ─────────────────────────────────────────────
# 노이즈 판별 규칙
# ─────────────────────────────────────────────

def _is_proc_noise(line: str) -> bool:
    """처리절차 라인이 노이즈인지 판별한다."""
    s = line.strip()

    # 화면 참조번호 (2.3.1.1. [UI-xxx])
    if re.match(r'^\d+\.\d+\.\d+', s):
        return True

    # 테이블 행 (| 구분)
    if ' | ' in s or re.match(r'^-+\s*\|', s):
        return True

    # 테이블 구분선
    if re.match(r'^[\s\-|]+$', s) and '---' in s:
        return True

    # 전화번호/팩스 패턴
    if re.match(r'^[\d-]{7,}$', s):
        return True

    # 입력필드 라벨 (* 필드명)
    if re.match(r'^\*\s+\S', s) and len(s) < 30:
        return True

    # 주소 패턴 (86 (도마동))
    if re.match(r'^\d+\s*\(', s):
        return True

    # 지역 주소 (xx시 xx구)
    if re.match(r'^[가-힣]+[시도]\s+[가-힣]+[구군시]', s) and len(s) < 30:
        return True

    # 단독 버튼/라벨 (3글자 이하, 동사 어미 없음)
    if len(s) <= 3 and not re.search(r'[다함됨음]$', s):
        return True

    # 알려진 노이즈 단어
    noise_words = {
        '도로명 검색', '기본정보', '검색', '조회', '닫기', '확인', '저장',
        'N/A', '…', 'No.', '선택', '다음', '이전', '취소',
        '공급업체', '제조업체', '기관정보', '담당자정보',
    }
    if s in noise_words:
        return True

    # 예시 데이터 (이메일, 이름 등 짧은 단독 단어)
    if re.match(r'^[a-z]+@', s):
        return True

    # 홍길동 등 예시 이름 패턴
    if re.match(r'^홍길동', s) and len(s) < 30:
        return True

    return False


def _is_개인정보_misplaced_table(line: str) -> bool:
    """개인정보 섹션에 잘못 포함된 기능정의/이벤트 테이블 행인지."""
    s = line.strip()
    # 기능정의 테이블: 구분 | 항목 한글명 | 필수 | 타입 | 길이 | 속성 | 설명
    if ' | ' in s and ('Char' in s or 'Date' in s or 'Number' in s):
        return True
    # 이벤트 테이블: 구분 | 이벤트 | 처리 내용 | 비고
    if ' | ' in s and ('버튼 클릭' in s or '화면 오픈' in s):
        return True
    return False


# ─────────────────────────────────────────────
# 섹션 정제
# ─────────────────────────────────────────────

def _clean_처리절차(section_text: str) -> str:
    """처리절차 섹션에서 노이즈를 제거한다."""
    lines = section_text.splitlines()
    cleaned = []

    for line in lines:
        s = line.strip()

        # 헤더 라인은 유지
        if s.startswith('### ') or s.startswith('## ') or not s:
            cleaned.append(line)
            continue

        # 리스트 항목 검사
        if s.startswith('- '):
            content = s[2:]
            if _is_proc_noise(content):
                continue
            cleaned.append(line)
        else:
            cleaned.append(line)

    return '\n'.join(cleaned)


def _clean_개인정보(section_text: str) -> tuple[str, list[str], list[str]]:
    """
    개인정보 섹션에서 잘못 포함된 테이블을 분리한다.
    Returns: (정제된 개인정보, 기능정의 행 목록, 이벤트 행 목록)
    """
    lines = section_text.splitlines()
    cleaned = []
    기능정의_rows = []
    이벤트_rows = []

    for line in lines:
        s = line.strip()
        if _is_개인정보_misplaced_table(s):
            if '버튼 클릭' in s or '화면 오픈' in s:
                이벤트_rows.append(s)
            else:
                기능정의_rows.append(s)
        else:
            cleaned.append(line)

    return '\n'.join(cleaned), 기능정의_rows, 이벤트_rows


def _supplement_empty_tables(
    content: str,
    extra_기능: list[str],
    extra_이벤트: list[str],
) -> str:
    """빈 기능정의/이벤트 테이블에 개인정보에서 분리된 행을 보충한다."""
    lines = content.splitlines()
    result = []
    i = 0

    while i < len(lines):
        result.append(lines[i])

        # 기능정의 테이블이 헤더+구분선만 있고 데이터가 없는 경우
        if lines[i].strip() == '## 화면 기능 정의' and extra_기능:
            # 다음 줄들이 헤더/구분선만 있는지 확인
            j = i + 1
            while j < len(lines) and (not lines[j].strip() or '---' in lines[j] or lines[j].strip().startswith('구분')):
                result.append(lines[j])
                j += 1
            # 빈 테이블이면 데이터 추가
            if j < len(lines) and (lines[j].strip().startswith('## ') or not lines[j].strip()):
                for row in extra_기능:
                    result.append(row)
            i = j
            continue

        # 이벤트 테이블도 동일
        if lines[i].strip() == '## 화면 이벤트 정의' and extra_이벤트:
            j = i + 1
            while j < len(lines) and (not lines[j].strip() or '---' in lines[j] or lines[j].strip().startswith('구분')):
                result.append(lines[j])
                j += 1
            if j < len(lines) and (lines[j].strip().startswith('## ') or not lines[j].strip()):
                for row in extra_이벤트:
                    result.append(row)
            i = j
            continue

        i += 1

    return '\n'.join(result)


# ─────────────────────────────────────────────
# 화면간 참조 링크 추출
# ─────────────────────────────────────────────

def extract_screen_references(content: str, screen_id: str) -> list[str]:
    """MD 내용에서 다른 화면 참조(UI-xxx)를 추출한다."""
    refs = set()
    for match in re.finditer(r'(UI-[A-Z0-9]+-\d+[A-Z]*\d*)', content):
        ref_id = match.group(1)
        if ref_id != screen_id:
            refs.add(ref_id)
    return sorted(refs)


def _add_references_section(content: str, refs: list[str]) -> str:
    """참조 화면 섹션을 추가한다."""
    if not refs:
        return content
    lines = content.rstrip().splitlines()
    lines.append("")
    lines.append("## 연관 화면")
    lines.append("")
    for ref in refs:
        lines.append(f"- [{ref}]({ref}.md)")
    lines.append("")
    return '\n'.join(lines)


# ─────────────────────────────────────────────
# 메인: 단일 파일 정제
# ─────────────────────────────────────────────

def clean_md(content: str) -> str:
    """단일 MD 파일을 정제한다."""
    # 프론트매터 분리
    parts = content.split('---', 2)
    if len(parts) >= 3:
        frontmatter = parts[0] + '---' + parts[1] + '---'
        body = parts[2]
    else:
        frontmatter = ''
        body = content

    # 화면ID 추출
    screen_id_match = re.search(r'화면ID:\s*(UI-[A-Z0-9]+-\d+[A-Z]*\d*)', frontmatter)
    screen_id = screen_id_match.group(1) if screen_id_match else ""

    # 섹션별 분리
    sections = re.split(r'(?=^## )', body, flags=re.MULTILINE)

    cleaned_sections = []
    extra_기능 = []
    extra_이벤트 = []

    for section in sections:
        header_match = re.match(r'^## (.+)', section)
        if not header_match:
            cleaned_sections.append(section)
            continue

        title = header_match.group(1).strip()

        if '처리절차' in title:
            cleaned_sections.append(_clean_처리절차(section))

        elif '개인정보' in title:
            cleaned_sec, extra_f, extra_e = _clean_개인정보(section)
            extra_기능.extend(extra_f)
            extra_이벤트.extend(extra_e)
            cleaned_sections.append(cleaned_sec)

        else:
            cleaned_sections.append(section)

    result = frontmatter + ''.join(cleaned_sections)

    # 빈 테이블 보충
    if extra_기능 or extra_이벤트:
        result = _supplement_empty_tables(result, extra_기능, extra_이벤트)

    # 화면간 참조 추가
    refs = extract_screen_references(result, screen_id)
    result = _add_references_section(result, refs)

    return result


# ─────────────────────────────────────────────
# 배치 처리
# ─────────────────────────────────────────────

def clean_directory(input_dir: str, output_dir: str) -> dict:
    """디렉토리 내 모든 MD 파일을 정제한다."""
    in_path = Path(input_dir)
    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    results = {"total": 0, "cleaned": 0, "noise_removed": 0, "refs_added": 0}

    for f in sorted(in_path.glob("*.md")):
        if f.name.startswith('_'):
            # 메타파일은 그대로 복사
            (out_path / f.name).write_text(f.read_text(encoding='utf-8'), encoding='utf-8')
            continue

        results["total"] += 1
        original = f.read_text(encoding='utf-8')
        original_lines = len(original.splitlines())

        cleaned = clean_md(original)
        cleaned_lines = len(cleaned.splitlines())

        (out_path / f.name).write_text(cleaned, encoding='utf-8')
        results["cleaned"] += 1

        removed = original_lines - cleaned_lines
        if removed > 0:
            results["noise_removed"] += removed

        if '## 연관 화면' in cleaned:
            results["refs_added"] += 1

    return results
