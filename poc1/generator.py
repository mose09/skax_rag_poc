"""
generator.py
분석된 패턴 및 변환된 MD 내용을 파일로 저장하고 관리한다.

실험(experiment) 구조:
  experiments/{doc_type}/
    patterns/{label}.md              ← 패턴 라벨별 저장
    patterns/{label}_meta.json
    outputs/{experiment_id}/         ← {패턴라벨}__{모드}__{모델}/
      {파일명}.md
    compare/                         ← 비교 결과
"""

import json
from datetime import datetime
from pathlib import Path


# ─────────────────────────────────────────────
# 실험 디렉토리 경로 헬퍼
# ─────────────────────────────────────────────

def _experiments_root(base_dir: str = "experiments") -> Path:
    return Path(base_dir)


def _patterns_dir(doc_type: str, base_dir: str = "experiments") -> Path:
    return _experiments_root(base_dir) / doc_type / "patterns"


def _outputs_dir(doc_type: str, base_dir: str = "experiments") -> Path:
    return _experiments_root(base_dir) / doc_type / "outputs"


def make_experiment_id(pattern_label: str, mode: str, provider: str, model: str) -> str:
    """실험 ID를 생성한다. 예: gpt4o_v1__hybrid__azure_openai__gpt4o"""
    safe_model = model.replace("/", "_").replace(":", "_")
    return f"{pattern_label}__{mode}__{provider}__{safe_model}"


# ─────────────────────────────────────────────
# 패턴 저장/로드 (라벨 기반)
# ─────────────────────────────────────────────

def save_pattern(
    doc_type: str,
    pattern_text: str,
    label: str,
    provider: str = "",
    model: str = "",
    base_dir: str = "experiments",
) -> str:
    """패턴 템플릿을 라벨 이름으로 저장한다."""
    out_dir = _patterns_dir(doc_type, base_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    file_path = out_dir / f"{label}.md"
    file_path.write_text(pattern_text, encoding="utf-8")

    meta_path = out_dir / f"{label}_meta.json"
    meta = {
        "doc_type": doc_type,
        "label": label,
        "provider": provider,
        "model": model,
        "created_at": datetime.now().isoformat(),
        "pattern_file": str(file_path),
        "char_count": len(pattern_text),
    }
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    return str(file_path)


def load_pattern(doc_type: str, label: str, base_dir: str = "experiments") -> str:
    """라벨 이름으로 패턴 템플릿을 불러온다."""
    file_path = _patterns_dir(doc_type, base_dir) / f"{label}.md"

    if not file_path.exists():
        available = list_patterns(doc_type, base_dir)
        avail_str = ", ".join(available) if available else "(없음)"
        raise FileNotFoundError(
            f"패턴 '{label}'을 찾을 수 없습니다: {file_path}\n"
            f"  사용 가능한 패턴: {avail_str}"
        )

    return file_path.read_text(encoding="utf-8")


def list_patterns(doc_type: str, base_dir: str = "experiments") -> list[dict]:
    """해당 유형의 패턴 목록을 반환한다."""
    patterns_path = _patterns_dir(doc_type, base_dir)
    if not patterns_path.exists():
        return []

    results = []
    for meta_file in sorted(patterns_path.glob("*_meta.json")):
        meta = json.loads(meta_file.read_text(encoding="utf-8"))
        results.append(meta)
    return results


# ─────────────────────────────────────────────
# 산출물 MD 저장 (실험 ID 기반)
# ─────────────────────────────────────────────

def save_md_output(
    doc_type: str,
    file_name: str,
    md_content: str,
    experiment_id: str,
    base_dir: str = "experiments",
) -> str:
    """변환된 MD를 실험 ID 디렉토리에 저장한다."""
    out_dir = _outputs_dir(doc_type, base_dir) / experiment_id
    out_dir.mkdir(parents=True, exist_ok=True)

    stem = Path(file_name).stem
    output_path = out_dir / f"{stem}.md"
    output_path.write_text(md_content, encoding="utf-8")

    # 실험 메타데이터 저장
    meta_path = out_dir / "_experiment_meta.json"
    if not meta_path.exists():
        parts = experiment_id.split("__")
        meta = {
            "experiment_id": experiment_id,
            "doc_type": doc_type,
            "pattern_label": parts[0] if len(parts) > 0 else "",
            "mode": parts[1] if len(parts) > 1 else "",
            "provider": parts[2] if len(parts) > 2 else "",
            "model": parts[3] if len(parts) > 3 else "",
            "created_at": datetime.now().isoformat(),
            "files": [],
        }
    else:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))

    # 파일 목록 업데이트
    file_entry = {"file_name": file_name, "output": str(output_path), "char_count": len(md_content)}
    existing_files = [f["file_name"] for f in meta.get("files", [])]
    if file_name not in existing_files:
        meta.setdefault("files", []).append(file_entry)
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    return str(output_path)


def list_experiments(doc_type: str, base_dir: str = "experiments") -> list[dict]:
    """해당 유형의 실험 목록을 반환한다."""
    outputs_path = _outputs_dir(doc_type, base_dir)
    if not outputs_path.exists():
        return []

    results = []
    for meta_file in sorted(outputs_path.glob("*/_experiment_meta.json")):
        meta = json.loads(meta_file.read_text(encoding="utf-8"))
        results.append(meta)
    return results


# ─────────────────────────────────────────────
# 통합 MD (레거시 호환)
# ─────────────────────────────────────────────

def append_to_unified_md(
    doc_type: str,
    file_name: str,
    md_content: str,
    experiment_id: str,
    base_dir: str = "experiments",
) -> str:
    """변환된 MD를 단일 통합 파일에 이어서 저장한다."""
    out_dir = _outputs_dir(doc_type, base_dir) / experiment_id
    out_dir.mkdir(parents=True, exist_ok=True)

    unified_path = out_dir / f"_unified.md"
    stem = Path(file_name).stem
    separator = f"\n\n---\n<!-- source: {stem} -->\n\n"

    with open(unified_path, "a", encoding="utf-8") as f:
        f.write(separator + md_content)

    return str(unified_path)


# ─────────────────────────────────────────────
# 결과 출력
# ─────────────────────────────────────────────

def print_summary(results: list[dict], token_info: dict | None = None) -> None:
    """처리 결과를 요약 출력한다."""
    success = [r for r in results if r.get("status") == "success"]
    failed = [r for r in results if r.get("status") == "error"]

    print("\n" + "=" * 60)
    print(f"처리 완료: {len(success)}개 성공 / {len(failed)}개 실패")
    for r in success:
        print(f"  ✅ {r['file']} → {r.get('output', '')}")
    for r in failed:
        print(f"  ❌ {r['file']}: {r.get('error', '')}")

    if token_info and token_info.get("calls", 0) > 0:
        print("-" * 60)
        print(f"📊 토큰 사용량")
        print(f"  LLM 호출 횟수:  {token_info['calls']}회")
        print(f"  입력 토큰:      {token_info['total_input']:,}")
        print(f"  출력 토큰:      {token_info['total_output']:,}")
        print(f"  총 토큰:        {token_info['total_tokens']:,}")

    print("=" * 60)
