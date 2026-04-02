"""
slide_renderer.py
pptx 슬라이드를 이미지(PNG)로 렌더링한다.

방식:
  1. LibreOffice headless (macOS/Linux)
  2. python-pptx + Pillow 폴백 (간이 렌더링)

출력:
  {output_dir}/{slide_001}.png, {slide_002}.png, ...
"""

import os
import subprocess
import tempfile
import shutil
from pathlib import Path


def render_with_libreoffice(pptx_path: str, output_dir: str) -> list[str]:
    """LibreOffice headless로 pptx → PNG 변환."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    # LibreOffice 경로 탐색
    lo_paths = [
        "/Applications/LibreOffice.app/Contents/MacOS/soffice",  # macOS
        "soffice",       # Linux PATH
        "libreoffice",   # Linux alternative
    ]
    lo_bin = None
    for p in lo_paths:
        if shutil.which(p) or Path(p).exists():
            lo_bin = p
            break

    if not lo_bin:
        raise RuntimeError(
            "LibreOffice가 설치되어 있지 않습니다.\n"
            "  macOS: brew install --cask libreoffice\n"
            "  Linux: sudo apt install libreoffice"
        )

    # 임시 디렉토리에서 변환 후 이동 (LibreOffice는 출력 위치 지정이 까다로움)
    with tempfile.TemporaryDirectory() as tmp_dir:
        cmd = [
            lo_bin,
            "--headless",
            "--convert-to", "png",
            "--outdir", tmp_dir,
            str(pptx_path),
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)

        if result.returncode != 0:
            raise RuntimeError(f"LibreOffice 변환 실패: {result.stderr}")

        # LibreOffice는 단일 PDF/PNG로 변환 → 슬라이드별 분할 필요
        # 대안: PDF로 변환 후 페이지별 이미지 추출
        # 여기서는 pdf2image 사용
        pdf_cmd = [
            lo_bin,
            "--headless",
            "--convert-to", "pdf",
            "--outdir", tmp_dir,
            str(pptx_path),
        ]
        subprocess.run(pdf_cmd, capture_output=True, text=True, timeout=300)

        pdf_file = Path(tmp_dir) / (Path(pptx_path).stem + ".pdf")
        if not pdf_file.exists():
            raise RuntimeError(f"PDF 변환 실패: {pdf_file}")

        # PDF → 페이지별 PNG
        try:
            from pdf2image import convert_from_path
            images = convert_from_path(str(pdf_file), dpi=150)
        except ImportError:
            raise RuntimeError(
                "pdf2image 패키지가 필요합니다: pip install pdf2image\n"
                "그리고 poppler 설치 필요: brew install poppler (macOS)"
            )

        image_paths = []
        for i, img in enumerate(images, 1):
            img_path = out / f"slide_{i:03d}.png"
            img.save(str(img_path), "PNG")
            image_paths.append(str(img_path))

    return image_paths


def render_slides(
    pptx_path: str,
    output_dir: str,
    screen_slide_map: dict[str, list[int]] | None = None,
) -> dict[str, list[str]]:
    """
    pptx 슬라이드를 이미지로 렌더링한다.

    Args:
        pptx_path:        pptx 파일 경로
        output_dir:       이미지 출력 디렉토리
        screen_slide_map: {화면ID: [슬라이드번호]} 매핑 (None이면 전체)

    Returns:
        {화면ID 또는 'all': [이미지경로]} 딕셔너리
    """
    image_paths = render_with_libreoffice(pptx_path, output_dir)

    if screen_slide_map is None:
        return {"all": image_paths}

    # 화면ID별 이미지 그룹핑
    result: dict[str, list[str]] = {}
    for screen_id, slide_nums in screen_slide_map.items():
        result[screen_id] = []
        for num in slide_nums:
            if 0 < num <= len(image_paths):
                result[screen_id].append(image_paths[num - 1])

    return result


def build_screen_slide_map(pptx_path: str) -> dict[str, list[int]]:
    """pptx에서 화면ID별 슬라이드 번호 매핑을 생성한다."""
    import re
    from poc1.extractor import extract_file

    content = extract_file(pptx_path)
    slides = re.split(r'^### 슬라이드 \d+\s*$', content, flags=re.MULTILINE)

    screen_map: dict[str, list[int]] = {}
    current_id = None

    for i, slide_text in enumerate(slides):
        if not slide_text.strip():
            continue
        match = re.search(r'(UI-[A-Z0-9]+-\d+[A-Z]*\d*)', slide_text)
        if match:
            current_id = match.group(1)
        if current_id:
            screen_map.setdefault(current_id, []).append(i)

    return screen_map
