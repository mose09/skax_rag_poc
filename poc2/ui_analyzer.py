"""
ui_analyzer.py
VLM으로 슬라이드 이미지에서 UI 컴포넌트를 추출하고,
POC-1 텍스트 MD와 병합하여 RAG용 최종 MD를 생성한다.

흐름:
  1. pptx → 슬라이드 이미지 렌더링
  2. 이미지 → VLM → UI 컴포넌트 YAML
  3. POC-1 텍스트 MD + VLM UI YAML → 최종 RAG MD
"""

import re
import yaml
import json
from pathlib import Path
from datetime import datetime

from poc1.llm_client import LLMProvider, token_tracker
from poc2.vlm_client import call_vlm, get_vlm_default_model
from poc2.slide_renderer import render_slides, build_screen_slide_map


def _parse_vlm_yaml(vlm_response: str) -> dict:
    """VLM 응답에서 YAML 블록을 파싱한다."""
    # ```yaml ... ``` 블록 추출
    yaml_match = re.search(r'```ya?ml\s*\n(.*?)```', vlm_response, re.DOTALL)
    if yaml_match:
        yaml_text = yaml_match.group(1)
    else:
        yaml_text = vlm_response

    try:
        return yaml.safe_load(yaml_text) or {}
    except yaml.YAMLError:
        return {"raw_response": vlm_response}


def _merge_md_and_vlm(poc1_md: str, vlm_data: dict) -> str:
    """POC-1 텍스트 MD에 VLM UI 컴포넌트 정보를 병합한다."""
    lines = poc1_md.splitlines()
    merged = []
    frontmatter_end = -1

    # 프론트매터 찾기
    dash_count = 0
    for i, line in enumerate(lines):
        merged.append(line)
        if line.strip() == '---':
            dash_count += 1
            if dash_count == 2:
                frontmatter_end = i
                break

    # 나머지 라인 추가
    for i in range(frontmatter_end + 1, len(lines)):
        line = lines[i]
        merged.append(line)

        # ## 구성 섹션 뒤에 VLM UI 컴포넌트 삽입
        if line.strip() == '## 구성' and vlm_data.get('UI컴포넌트'):
            # 기존 구성 내용은 유지하고, 뒤에 VLM 데이터 추가
            pass

    # VLM 섹션 추가 (기존 내용 뒤에)
    if vlm_data.get('UI컴포넌트'):
        merged.append("")
        merged.append("## UI 컴포넌트 (VLM 추출)")
        merged.append("")
        merged.append("| 영역 | 유형 | 라벨 | 필수 |")
        merged.append("|------|------|------|------|")
        for comp in vlm_data['UI컴포넌트']:
            area = comp.get('영역', '')
            ctype = comp.get('type', '')
            label = comp.get('label', '')
            required = '필수' if comp.get('필수') else ''
            merged.append(f"| {area} | {ctype} | {label} | {required} |")
        merged.append("")

    if vlm_data.get('화면구성'):
        merged.append("## 화면 레이아웃 (VLM 추출)")
        merged.append("")
        for area in vlm_data['화면구성']:
            name = area.get('영역', '')
            pos = area.get('위치', '')
            merged.append(f"- [{name}] {pos}")
        merged.append("")

    if vlm_data.get('화면흐름'):
        merged.append("## 화면 흐름 (VLM 추출)")
        merged.append("")
        flows = vlm_data['화면흐름']
        if isinstance(flows, list):
            for flow in flows:
                merged.append(f"- {flow}")
        elif isinstance(flows, str):
            merged.append(f"- {flows}")
        merged.append("")

    return "\n".join(merged)


def analyze_screen_with_vlm(
    image_paths: list[str],
    provider: LLMProvider,
    model: str | None = None,
    max_tokens: int = 4096,
) -> dict:
    """
    화면 슬라이드 이미지들을 VLM으로 분석한다.
    여러 슬라이드가 있으면 첫 번째 (레이아웃) 이미지를 사용.

    Returns:
        파싱된 UI 컴포넌트 딕셔너리
    """
    if not image_paths:
        return {}

    # 첫 번째 이미지 (보통 레이아웃 슬라이드)
    image_path = image_paths[0]
    vlm_response = call_vlm(
        provider=provider,
        image_path=image_path,
        model=model,
        max_tokens=max_tokens,
    )
    return _parse_vlm_yaml(vlm_response)


def process_ui_design(
    pptx_path: str,
    poc1_md_dir: str,
    output_dir: str,
    provider: LLMProvider = LLMProvider.AZURE_OPENAI,
    model: str | None = None,
    max_screens: int | None = None,
) -> dict:
    """
    UI설계서 pptx를 VLM으로 분석하고 POC-1 MD와 병합한다.

    Args:
        pptx_path:   pptx 파일 경로
        poc1_md_dir: POC-1에서 생성된 화면별 MD 디렉토리
        output_dir:  최종 RAG MD 출력 디렉토리
        provider:    VLM 프로바이더
        model:       VLM 모델명
        max_screens: 처리할 최대 화면 수 (None=전체)

    Returns:
        처리 결과 요약
    """
    import sys

    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    # 1. 슬라이드 이미지 렌더링
    images_dir = out_path / "_images"
    screen_map = build_screen_slide_map(pptx_path)

    print(f"  슬라이드 이미지 렌더링 중...", file=sys.stderr)
    screen_images = render_slides(pptx_path, str(images_dir), screen_map)

    # 2. POC-1 MD 파일 로드
    poc1_path = Path(poc1_md_dir)
    poc1_mds = {}
    for f in poc1_path.glob("UI-*.md"):
        screen_id = f.stem
        poc1_mds[screen_id] = f.read_text(encoding="utf-8")

    # 3. 화면별 VLM 분석 + MD 병합
    results = {"success": [], "failed": [], "skipped": []}
    screen_ids = sorted(screen_images.keys())

    if max_screens:
        screen_ids = screen_ids[:max_screens]

    for i, screen_id in enumerate(screen_ids, 1):
        images = screen_images.get(screen_id, [])
        poc1_md = poc1_mds.get(screen_id, "")

        if not images:
            results["skipped"].append(screen_id)
            continue

        print(f"  [{i}/{len(screen_ids)}] {screen_id} VLM 분석 중...", file=sys.stderr)

        try:
            # VLM 분석
            vlm_data = analyze_screen_with_vlm(
                images, provider=provider, model=model,
            )

            # POC-1 MD가 있으면 병합, 없으면 VLM 결과만
            if poc1_md:
                final_md = _merge_md_and_vlm(poc1_md, vlm_data)
            else:
                # VLM 결과만으로 MD 생성
                final_md = _vlm_only_md(screen_id, vlm_data)

            # 저장
            out_file = out_path / f"{screen_id}.md"
            out_file.write_text(final_md, encoding="utf-8")

            results["success"].append(screen_id)

        except Exception as e:
            print(f"    실패: {e}", file=sys.stderr)
            results["failed"].append({"screen_id": screen_id, "error": str(e)})

    # 메타데이터 저장
    meta = {
        "pptx": pptx_path,
        "poc1_md_dir": poc1_md_dir,
        "provider": provider.value,
        "model": model or get_vlm_default_model(provider),
        "created_at": datetime.now().isoformat(),
        "total_screens": len(screen_ids),
        "success": len(results["success"]),
        "failed": len(results["failed"]),
        "skipped": len(results["skipped"]),
        "tokens": token_tracker.summary(),
    }
    (out_path / "_meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    return results


def _vlm_only_md(screen_id: str, vlm_data: dict) -> str:
    """VLM 결과만으로 MD를 생성한다."""
    info = vlm_data.get("화면정보", {})
    lines = [
        "---",
        f"화면ID: {info.get('화면ID', screen_id)}",
        f"화면명: {info.get('화면명', '')}",
        f"업무분류: {info.get('업무분류', '')}",
        f"사용자: {info.get('사용자', '')}",
        "source: VLM",
        "---",
        "",
        f"# [{screen_id}] {info.get('화면명', screen_id)}",
        "",
    ]

    if vlm_data.get('UI컴포넌트'):
        lines.append("## UI 컴포넌트")
        lines.append("")
        lines.append("| 영역 | 유형 | 라벨 | 필수 |")
        lines.append("|------|------|------|------|")
        for comp in vlm_data['UI컴포넌트']:
            lines.append(
                f"| {comp.get('영역', '')} | {comp.get('type', '')} "
                f"| {comp.get('label', '')} | {'필수' if comp.get('필수') else ''} |"
            )
        lines.append("")

    if vlm_data.get('화면흐름'):
        lines.append("## 화면 흐름")
        lines.append("")
        flows = vlm_data['화면흐름']
        if isinstance(flows, list):
            for f in flows:
                lines.append(f"- {f}")
        lines.append("")

    return "\n".join(lines)
