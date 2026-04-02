"""
extractor.py
산출물 파일(xlsx, pptx, docx)에서 텍스트 및 구조 정보를 추출한다.
"""

from pathlib import Path
from typing import Any


def extract_xlsx(file_path: str) -> str:
    """Excel 파일에서 시트별 텍스트 구조를 추출한다."""
    import openpyxl

    wb = openpyxl.load_workbook(file_path, data_only=True)
    sections = []

    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        rows_text = []

        for row in ws.iter_rows(values_only=True):
            cells = [str(cell).strip() if cell is not None else "" for cell in row]
            # 빈 행 제외
            if any(c for c in cells):
                rows_text.append(" | ".join(cells))

        if rows_text:
            sections.append(f"### 시트: {sheet_name}\n" + "\n".join(rows_text))

    return "\n\n".join(sections)


def _is_ui_mockup_shape(shape) -> bool:
    """UI 목업 요소(버튼, 입력필드 라벨 등)인지 판별한다.

    판별 기준:
      - AUTO_SHAPE 타입 + 면적 0.5 inch² 이하 → UI 목업 요소
      - TEXT_BOX 타입은 설명 텍스트로 간주 (유효)
      - TABLE 타입은 항상 유효
    """
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    if shape.shape_type == MSO_SHAPE_TYPE.TABLE:
        return False

    if shape.shape_type == MSO_SHAPE_TYPE.TEXT_BOX:
        return False

    # AUTO_SHAPE, FREEFORM 등: 면적 기반 판별
    w = shape.width / 914400 if shape.width else 0  # inches
    h = shape.height / 914400 if shape.height else 0
    area = w * h

    # 0.5 inch² 이하면 UI 목업 요소 (버튼, 라벨 등)
    if area < 0.5:
        return True

    return False


def extract_pptx(file_path: str) -> str:
    """PowerPoint 파일에서 슬라이드별 텍스트와 테이블을 추출한다.

    UI 목업 shape(작은 AUTO_SHAPE)는 제외하고,
    설명 텍스트(TEXT_BOX)와 테이블만 추출한다.
    """
    from pptx import Presentation

    prs = Presentation(file_path)
    slides_text = []

    for i, slide in enumerate(prs.slides, 1):
        lines = [f"### 슬라이드 {i}"]

        # 슬라이드 제목 우선 추출
        if slide.shapes.title and slide.shapes.title.text.strip():
            lines.append(f"**제목**: {slide.shapes.title.text.strip()}")

        for shape in slide.shapes:
            # UI 목업 요소는 스킵
            if _is_ui_mockup_shape(shape):
                continue

            # 텍스트 박스
            if shape.has_text_frame and shape != slide.shapes.title:
                for para in shape.text_frame.paragraphs:
                    text = para.text.strip()
                    if text:
                        indent = "  " * para.level if para.level else ""
                        lines.append(f"{indent}{text}")

            # 테이블
            if shape.has_table:
                lines.append("")
                table = shape.table
                for r_idx, row in enumerate(table.rows):
                    row_cells = [cell.text.strip().replace("\n", " ") for cell in row.cells]
                    lines.append(" | ".join(row_cells))
                    if r_idx == 0:
                        lines.append(" | ".join(["---"] * len(row_cells)))
                lines.append("")

        if len(lines) > 1:
            slides_text.append("\n".join(lines))

    return "\n\n".join(slides_text)


def extract_docx(file_path: str) -> str:
    """Word 파일에서 단락 및 테이블을 추출한다."""
    from docx import Document

    doc = Document(file_path)
    lines = []

    for para in doc.paragraphs:
        text = para.text.strip()
        if not text:
            continue

        style_name = para.style.name

        # 헤딩 처리
        if style_name.startswith("Heading"):
            try:
                level = int(style_name.replace("Heading ", ""))
            except ValueError:
                level = 2
            lines.append(f"{'#' * level} {text}")
        else:
            lines.append(text)

    for table in doc.tables:
        lines.append("")
        for r_idx, row in enumerate(table.rows):
            row_cells = [cell.text.strip().replace("\n", " ") for cell in row.cells]
            lines.append(" | ".join(row_cells))
            if r_idx == 0:
                lines.append(" | ".join(["---"] * len(row_cells)))
        lines.append("")

    return "\n".join(lines)


def extract_file(file_path: str) -> str:
    """파일 확장자에 따라 적합한 파서를 선택하여 텍스트를 추출한다."""
    ext = Path(file_path).suffix.lower()

    extractors = {
        ".xlsx": extract_xlsx,
        ".pptx": extract_pptx,
        ".docx": extract_docx,
        ".doc": extract_docx,
    }

    if ext not in extractors:
        raise ValueError(f"지원하지 않는 파일 형식입니다: {ext} (지원: {list(extractors.keys())})")

    return extractors[ext](file_path)


def extract_all_from_dir(directory: str) -> dict[str, str]:
    """디렉토리 내 모든 지원 파일을 추출하여 {파일명: 내용} 딕셔너리로 반환한다."""
    supported_exts = {".xlsx", ".pptx", ".docx", ".doc"}
    result: dict[str, str] = {}

    for path in Path(directory).iterdir():
        if path.suffix.lower() in supported_exts:
            try:
                result[path.name] = extract_file(str(path))
            except Exception as e:
                print(f"[경고] {path.name} 추출 실패: {e}")

    return result
