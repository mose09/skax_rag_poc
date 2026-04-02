"""
comparator.py
실험 결과(패턴 + LLM 조합별 MD)를 비교 분석한다.

비교 항목:
  - 문자 수 / 줄 수
  - 섹션 구조 (## 헤더)
  - 테이블 행 수
  - 주석 태그 (<!-- 반복/필수/선택 -->)
  - 실제 내용 diff
"""

import json
import re
from pathlib import Path
from datetime import datetime
from difflib import SequenceMatcher


def _count_sections(text: str) -> list[str]:
    """## 레벨 섹션 헤더 목록 추출."""
    return re.findall(r'^##\s+(.+?)(?:\s*<!--.*-->)?$', text, re.MULTILINE)


def _count_tables(text: str) -> int:
    """테이블 행 수 (| 포함 줄)."""
    return sum(1 for line in text.splitlines()
               if ' | ' in line and not re.match(r'^[\s\-|]+$', line))


def _count_annotations(text: str) -> dict[str, int]:
    """주석 태그 개수."""
    return {
        "반복": len(re.findall(r'<!--\s*반복', text)),
        "필수": len(re.findall(r'<!--\s*필수', text)),
        "선택": len(re.findall(r'<!--\s*선택', text)),
    }


def _similarity(text_a: str, text_b: str) -> float:
    """두 텍스트의 유사도 (0~1)."""
    return SequenceMatcher(None, text_a, text_b).ratio()


def analyze_single(file_path: str) -> dict:
    """단일 MD 파일의 통계를 반환한다."""
    text = Path(file_path).read_text(encoding="utf-8")
    lines = text.splitlines()

    return {
        "file": str(file_path),
        "chars": len(text),
        "lines": len(lines),
        "sections": _count_sections(text),
        "section_count": len(_count_sections(text)),
        "table_rows": _count_tables(text),
        "annotations": _count_annotations(text),
    }


def compare_experiments(
    doc_type: str,
    base_dir: str = "experiments",
    file_stem: str | None = None,
) -> dict:
    """
    동일 유형의 모든 실험 결과를 비교한다.

    Args:
        doc_type: 산출물 유형
        base_dir: experiments 루트
        file_stem: 특정 파일만 비교 (None이면 공통 파일 전부)

    Returns:
        비교 결과 딕셔너리
    """
    outputs_dir = Path(base_dir) / doc_type / "outputs"
    if not outputs_dir.exists():
        return {"error": f"실험 결과가 없습니다: {outputs_dir}"}

    # 모든 실험 수집
    experiments = {}
    for meta_file in sorted(outputs_dir.glob("*/_experiment_meta.json")):
        meta = json.loads(meta_file.read_text(encoding="utf-8"))
        exp_id = meta["experiment_id"]
        exp_dir = meta_file.parent

        md_files = {}
        for md_file in sorted(exp_dir.glob("*.md")):
            if md_file.name.startswith("_"):
                continue
            md_files[md_file.stem] = str(md_file)

        experiments[exp_id] = {
            "meta": meta,
            "files": md_files,
        }

    if not experiments:
        return {"error": "실험 결과가 없습니다."}

    # 공통 파일 찾기
    all_file_stems = [set(exp["files"].keys()) for exp in experiments.values()]
    common_stems = set.intersection(*all_file_stems) if all_file_stems else set()

    if file_stem:
        common_stems = {file_stem} if file_stem in common_stems else set()

    # 파일별 비교
    comparisons = {}
    for stem in sorted(common_stems):
        file_stats = {}
        for exp_id, exp_data in experiments.items():
            file_path = exp_data["files"].get(stem)
            if file_path:
                file_stats[exp_id] = analyze_single(file_path)

        # 유사도 매트릭스
        exp_ids = list(file_stats.keys())
        similarities = {}
        for i, id_a in enumerate(exp_ids):
            for j, id_b in enumerate(exp_ids):
                if i < j:
                    text_a = Path(file_stats[id_a]["file"]).read_text(encoding="utf-8")
                    text_b = Path(file_stats[id_b]["file"]).read_text(encoding="utf-8")
                    sim = _similarity(text_a, text_b)
                    similarities[f"{id_a} vs {id_b}"] = round(sim * 100, 1)

        comparisons[stem] = {
            "stats": file_stats,
            "similarities": similarities,
        }

    return {
        "doc_type": doc_type,
        "experiment_count": len(experiments),
        "experiments": {eid: e["meta"] for eid, e in experiments.items()},
        "common_files": sorted(common_stems),
        "comparisons": comparisons,
    }


def generate_compare_report(
    doc_type: str,
    base_dir: str = "experiments",
) -> str:
    """비교 결과를 Markdown 리포트로 생성한다."""
    result = compare_experiments(doc_type, base_dir)

    if "error" in result:
        return f"# 비교 실패\n\n{result['error']}"

    lines = [
        f"# POC-1 실험 비교 리포트: {doc_type}",
        f"생성일: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        "",
        f"## 실험 목록 ({result['experiment_count']}개)",
        "",
        "| # | 실험 ID | 패턴 | 모드 | 프로바이더 | 모델 |",
        "|---|---------|------|------|-----------|------|",
    ]

    for i, (exp_id, meta) in enumerate(result["experiments"].items(), 1):
        lines.append(
            f"| {i} | `{exp_id}` | {meta.get('pattern_label', '')} "
            f"| {meta.get('mode', '')} | {meta.get('provider', '')} "
            f"| {meta.get('model', '')} |"
        )

    lines.append("")

    for file_stem, comp in result["comparisons"].items():
        lines.append(f"## 파일: {file_stem}")
        lines.append("")

        # 통계 테이블
        lines.append("### 기본 통계")
        lines.append("| 실험 | 글자 수 | 줄 수 | 섹션 수 | 테이블 행 | 반복 | 필수 | 선택 |")
        lines.append("|------|--------|-------|--------|----------|------|------|------|")

        for exp_id, stats in comp["stats"].items():
            ann = stats["annotations"]
            short_id = exp_id.split("__", 1)[0] + "..." if len(exp_id) > 30 else exp_id
            lines.append(
                f"| `{short_id}` | {stats['chars']:,} | {stats['lines']} "
                f"| {stats['section_count']} | {stats['table_rows']} "
                f"| {ann['반복']} | {ann['필수']} | {ann['선택']} |"
            )

        lines.append("")

        # 섹션 구조 비교
        lines.append("### 섹션 구조")
        for exp_id, stats in comp["stats"].items():
            short_id = exp_id.split("__", 1)[0] + "..."
            sections = " → ".join(stats["sections"]) if stats["sections"] else "(섹션 없음)"
            lines.append(f"- `{short_id}`: {sections}")

        lines.append("")

        # 유사도
        if comp["similarities"]:
            lines.append("### 유사도")
            for pair, sim in comp["similarities"].items():
                lines.append(f"- {pair}: **{sim}%**")
            lines.append("")

    return "\n".join(lines)


def save_compare_report(
    doc_type: str,
    base_dir: str = "experiments",
) -> str:
    """비교 리포트를 파일로 저장한다."""
    report = generate_compare_report(doc_type, base_dir)

    compare_dir = Path(base_dir) / doc_type / "compare"
    compare_dir.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    report_path = compare_dir / f"compare_{timestamp}.md"
    report_path.write_text(report, encoding="utf-8")

    return str(report_path)
