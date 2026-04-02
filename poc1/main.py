"""
main.py
POC-1 실험 관리 CLI.

사용법:
    # 1단계: 패턴 생성 (라벨 지정, 여러 개 생성 가능)
    python -m poc1.main analyze -t ui_design -s sample.pptx --label gpt4o_v1
    python -m poc1.main analyze -t ui_design -s sample.pptx --label gpt4o_v2 --provider azure_openai

    # 패턴 목록 확인
    python -m poc1.main patterns -t ui_design

    # 2단계: 산출물 MD 변환 (패턴 + 모드 + LLM 조합 선택)
    python -m poc1.main convert -t ui_design -i docs/ --pattern-label gpt4o_v1 --mode hybrid
    python -m poc1.main convert -t ui_design -i docs/ --pattern-label gpt4o_v1 --mode llm --provider ollama --model llama3

    # 실험 목록 확인
    python -m poc1.main experiments -t ui_design

    # 3단계: 비교 분석
    python -m poc1.main compare -t ui_design
"""

import os
import typer
from pathlib import Path
from dotenv import load_dotenv
from rich.console import Console
from rich.table import Table
from rich.progress import Progress, SpinnerColumn, TextColumn

from poc1.extractor import extract_file, extract_all_from_dir
from poc1.analyzer import analyze_pattern, convert_to_md, review_md
from poc1.rule_converter import convert_by_rule
from poc1.pattern_engine import convert_with_pattern
from poc1.llm_client import LLMProvider, check_api_key, get_default_model, token_tracker
from poc1.generator import (
    save_pattern,
    load_pattern,
    list_patterns,
    save_md_output,
    list_experiments,
    make_experiment_id,
    append_to_unified_md,
    print_summary,
)
from poc1.comparator import generate_compare_report, save_compare_report

load_dotenv()

app = typer.Typer(help="POC-1: 산출물 패턴 분석 & MD 변환 실험 관리 CLI")
console = Console()

DOC_TYPES = ["ui_design", "program_design", "menu"]
PROVIDERS = [p.value for p in LLMProvider]
MODES = ["pattern", "hybrid", "llm", "rule"]


def _check_api_key(provider: LLMProvider):
    ok, msg = check_api_key(provider)
    if not ok:
        console.print(f"[red]{msg}[/red]")
        raise typer.Exit(1)


def _validate_type(doc_type: str):
    if doc_type not in DOC_TYPES:
        console.print(f"[red]지원하지 않는 산출물 유형: {doc_type}[/red]  사용 가능: {DOC_TYPES}")
        raise typer.Exit(1)


# ─────────────────────────────────────────────
# 1. analyze: 패턴 MD 생성 (라벨 지정)
# ─────────────────────────────────────────────
@app.command()
def analyze(
    type: str = typer.Option(..., "--type", "-t", help=f"산출물 유형: {DOC_TYPES}"),
    sample: str = typer.Option(..., "--sample", "-s", help="샘플 파일 경로"),
    label: str = typer.Option(..., "--label", "-l", help="패턴 라벨 (예: gpt4o_v1, llama3_v1)"),
    provider: str = typer.Option("azure_openai", "--provider", "-p", help=f"LLM 프로바이더: {PROVIDERS}"),
    model: str = typer.Option(None, "--model", help="모델명 (미지정 시 프로바이더 기본값)"),
    base_dir: str = typer.Option("experiments", "--base-dir", help="실험 루트 디렉토리"),
):
    """샘플 파일을 분석하여 패턴 MD를 생성합니다. --label로 구분하여 여러 개 생성 가능."""
    _validate_type(type)
    llm_provider = LLMProvider(provider)
    _check_api_key(llm_provider)
    token_tracker.reset()

    resolved_model = model or get_default_model(llm_provider)

    console.print(f"\n[bold cyan]📄 파일 추출 중:[/bold cyan] {sample}")
    content = extract_file(sample)
    console.print(f"  추출 완료 ({len(content):,} 글자)")

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
    ) as progress:
        task = progress.add_task(
            f"LLM({provider}/{resolved_model})으로 패턴 분석 중...", total=None
        )
        pattern = analyze_pattern(
            doc_type=type,
            content=content,
            file_name=Path(sample).name,
            provider=llm_provider,
            model=model,
        )
        progress.remove_task(task)

    saved_path = save_pattern(type, pattern, label, provider, resolved_model, base_dir)
    console.print(f"\n[bold green]✅ 패턴 저장:[/bold green] {saved_path}")
    console.print(f"   라벨: [cyan]{label}[/cyan]  |  LLM: {provider}/{resolved_model}")

    t = token_tracker.summary()
    if t["calls"] > 0:
        console.print(f"   📊 토큰: 입력 {t['total_input']:,} + 출력 {t['total_output']:,} = [bold]{t['total_tokens']:,}[/bold]")

    console.print("\n[dim]─── 패턴 미리보기 (처음 500자) ───[/dim]")
    console.print(pattern[:500] + ("..." if len(pattern) > 500 else ""))


# ─────────────────────────────────────────────
# 2. patterns: 패턴 목록 조회
# ─────────────────────────────────────────────
@app.command()
def patterns(
    type: str = typer.Option(..., "--type", "-t", help=f"산출물 유형: {DOC_TYPES}"),
    base_dir: str = typer.Option("experiments", "--base-dir"),
):
    """생성된 패턴 목록을 조회합니다."""
    _validate_type(type)

    items = list_patterns(type, base_dir)
    if not items:
        console.print(f"[yellow]{type} 패턴이 없습니다. analyze 명령으로 생성하세요.[/yellow]")
        return

    table = Table(title=f"📐 {type} 패턴 목록")
    table.add_column("#", style="dim")
    table.add_column("라벨", style="cyan bold")
    table.add_column("프로바이더")
    table.add_column("모델")
    table.add_column("글자 수", justify="right")
    table.add_column("생성일")

    for i, meta in enumerate(items, 1):
        table.add_row(
            str(i),
            meta.get("label", ""),
            meta.get("provider", ""),
            meta.get("model", ""),
            f"{meta.get('char_count', 0):,}",
            meta.get("created_at", "")[:16],
        )

    console.print(table)


# ─────────────────────────────────────────────
# 3. convert: 산출물 MD 변환 (패턴 + 모드 + LLM 선택)
# ─────────────────────────────────────────────
@app.command()
def convert(
    type: str = typer.Option(..., "--type", "-t", help=f"산출물 유형: {DOC_TYPES}"),
    input: str = typer.Option(..., "--input", "-i", help="변환할 파일 또는 디렉토리"),
    pattern_label: str = typer.Option("rule", "--pattern-label", "-l", help="사용할 패턴 라벨 (rule 모드는 불필요)"),
    mode: str = typer.Option("hybrid", "--mode", "-m", help=f"변환 모드: {MODES}"),
    provider: str = typer.Option("azure_openai", "--provider", "-p", help=f"LLM 프로바이더: {PROVIDERS}"),
    model: str = typer.Option(None, "--model", help="모델명 (미지정 시 프로바이더 기본값)"),
    unified: bool = typer.Option(False, "--unified", help="전체 통합 MD 파일로 저장"),
    base_dir: str = typer.Option("experiments", "--base-dir"),
):
    """패턴 + LLM 조합을 선택하여 산출물을 MD로 변환합니다."""
    _validate_type(type)
    if mode not in MODES:
        console.print(f"[red]지원하지 않는 모드: {mode}[/red]  사용 가능: {MODES}")
        raise typer.Exit(1)

    token_tracker.reset()
    llm_provider = LLMProvider(provider)
    if mode in ("llm", "hybrid"):
        _check_api_key(llm_provider)

    resolved_model = model or (get_default_model(llm_provider) if mode in ("llm", "hybrid") else "none")

    # 패턴 로드 (pattern, llm 모드에서 필요)
    pattern = None
    if mode in ("pattern", "llm"):
        try:
            pattern = load_pattern(type, pattern_label, base_dir)
            console.print(f"[cyan]📐 패턴 로드:[/cyan] {pattern_label}")
        except FileNotFoundError as e:
            console.print(f"[red]❌ {e}[/red]")
            raise typer.Exit(1)

    # 실험 ID 생성
    experiment_id = make_experiment_id(pattern_label, mode, provider, resolved_model)

    mode_labels = {
        "pattern": "패턴 기반 (LLM 미사용)",
        "rule": "규칙 기반 (LLM 미사용)",
        "hybrid": "하이브리드 (규칙+LLM보정)",
        "llm": "LLM 전체",
    }
    console.print(f"\n[bold cyan]변환 모드:[/bold cyan] {mode_labels[mode]}")
    console.print(f"[bold cyan]실험 ID:[/bold cyan]  {experiment_id}")

    # 입력 파일 목록
    input_path = Path(input)
    if input_path.is_file():
        files = {input_path.name: extract_file(str(input_path))}
    elif input_path.is_dir():
        files = extract_all_from_dir(str(input_path))
    else:
        console.print(f"[red]경로를 찾을 수 없습니다: {input}[/red]")
        raise typer.Exit(1)

    if not files:
        console.print("[yellow]변환할 파일이 없습니다.[/yellow]")
        raise typer.Exit(0)

    console.print(f"[bold]총 {len(files)}개 파일 변환 시작[/bold]\n")
    results = []

    for file_name, content in files.items():
        console.print(f"  → [cyan]{file_name}[/cyan] ({mode})")
        try:
            if mode == "pattern":
                # 화면ID별 개별 파일 생성
                screen_mds = convert_with_pattern(
                    pattern_text=pattern, extracted_content=content, doc_type=type,
                )
                for screen_id, md_content in screen_mds.items():
                    out_path = save_md_output(
                        type, f"{screen_id}.md", md_content, experiment_id, base_dir,
                    )
                results.append({
                    "file": file_name,
                    "status": "success",
                    "output": f"{len(screen_mds)}개 화면 → {base_dir}/{type}/outputs/{experiment_id}/",
                })
                console.print(f"    [green]{len(screen_mds)}개 화면 개별 파일 생성[/green]")
                continue

            elif mode == "rule":
                md_content = convert_by_rule(doc_type=type, content=content)

            elif mode == "hybrid":
                rule_md = convert_by_rule(doc_type=type, content=content)
                console.print(f"    [dim]규칙 변환 ({len(rule_md):,}자) → LLM 보정 중...[/dim]")
                md_content = review_md(
                    doc_type=type, rule_converted_md=rule_md,
                    file_name=file_name, provider=llm_provider, model=model,
                )

            else:  # llm
                md_content = convert_to_md(
                    doc_type=type, content=content, pattern=pattern,
                    file_name=file_name, provider=llm_provider, model=model,
                )

            if unified:
                out_path = append_to_unified_md(type, file_name, md_content, experiment_id, base_dir)
            else:
                out_path = save_md_output(type, file_name, md_content, experiment_id, base_dir)

            results.append({"file": file_name, "status": "success", "output": out_path})

        except Exception as e:
            console.print(f"    [red]실패: {e}[/red]")
            results.append({"file": file_name, "status": "error", "error": str(e)})

    print_summary(results, token_tracker.summary())


# ─────────────────────────────────────────────
# 4. experiments: 실험 목록 조회
# ─────────────────────────────────────────────
@app.command()
def experiments(
    type: str = typer.Option(..., "--type", "-t", help=f"산출물 유형: {DOC_TYPES}"),
    base_dir: str = typer.Option("experiments", "--base-dir"),
):
    """실행된 실험(변환 결과) 목록을 조회합니다."""
    _validate_type(type)

    items = list_experiments(type, base_dir)
    if not items:
        console.print(f"[yellow]{type} 실험 결과가 없습니다. convert 명령으로 생성하세요.[/yellow]")
        return

    table = Table(title=f"🧪 {type} 실험 목록")
    table.add_column("#", style="dim")
    table.add_column("패턴", style="cyan")
    table.add_column("모드", style="green")
    table.add_column("프로바이더")
    table.add_column("모델")
    table.add_column("파일 수", justify="right")
    table.add_column("생성일")

    for i, meta in enumerate(items, 1):
        file_count = len(meta.get("files", []))
        table.add_row(
            str(i),
            meta.get("pattern_label", ""),
            meta.get("mode", ""),
            meta.get("provider", ""),
            meta.get("model", ""),
            str(file_count),
            meta.get("created_at", "")[:16],
        )

    console.print(table)


# ─────────────────────────────────────────────
# 5. compare: 실험 결과 비교 분석
# ─────────────────────────────────────────────
@app.command()
def compare(
    type: str = typer.Option(..., "--type", "-t", help=f"산출물 유형: {DOC_TYPES}"),
    base_dir: str = typer.Option("experiments", "--base-dir"),
    save: bool = typer.Option(True, "--save/--no-save", help="리포트 파일 저장 여부"),
):
    """실험 결과를 비교 분석합니다. 패턴/LLM 조합별 차이를 보여줍니다."""
    _validate_type(type)

    console.print(f"\n[bold cyan]📊 {type} 실험 비교 분석[/bold cyan]\n")

    report = generate_compare_report(type, base_dir)

    if save:
        report_path = save_compare_report(type, base_dir)
        console.print(f"[green]📄 리포트 저장:[/green] {report_path}\n")

    console.print(report)


# ─────────────────────────────────────────────
# 6. run-all: 전체 자동 실행 (단일 조합)
# ─────────────────────────────────────────────
@app.command(name="run-all")
def run_all(
    samples_dir: str = typer.Option("samples", "--samples-dir", help="샘플 루트 디렉토리"),
    label: str = typer.Option(..., "--label", "-l", help="패턴 라벨"),
    mode: str = typer.Option("hybrid", "--mode", "-m", help=f"변환 모드: {MODES}"),
    provider: str = typer.Option("azure_openai", "--provider", "-p", help=f"LLM 프로바이더: {PROVIDERS}"),
    model: str = typer.Option(None, "--model", help="모델명"),
    base_dir: str = typer.Option("experiments", "--base-dir"),
):
    """
    samples/ 하위를 순회하며 패턴 분석 → 변환을 한 번에 실행합니다.

    예시:
        python -m poc1.main run-all --label gpt4o_v1 --mode hybrid
        python -m poc1.main run-all --label llama3_v1 --provider ollama --model llama3
    """
    token_tracker.reset()
    llm_provider = LLMProvider(provider)
    if mode in ("llm", "hybrid"):
        _check_api_key(llm_provider)

    resolved_model = model or (get_default_model(llm_provider) if mode != "rule" else "none")
    mode_labels = {"rule": "규칙 기반", "hybrid": "하이브리드", "llm": "LLM 전체"}
    console.print(
        f"\n[bold cyan]🚀 POC-1 전체 실행[/bold cyan]"
        f"  라벨: {label} | 모드: {mode_labels[mode]} | LLM: {provider}/{resolved_model}\n"
    )

    for doc_type in DOC_TYPES:
        type_dir = Path(samples_dir) / doc_type
        if not type_dir.exists():
            console.print(f"[yellow]  skip: {type_dir} 디렉토리 없음[/yellow]")
            continue

        files = list(type_dir.iterdir())
        if not files:
            console.print(f"[yellow]  skip: {type_dir} 파일 없음[/yellow]")
            continue

        sample_file = files[0]
        console.rule(f"[bold]{doc_type}[/bold]")
        console.print(f"  샘플: {sample_file.name}")

        # LLM 모드에서만 패턴 생성
        if mode in ("llm", "hybrid"):
            content = extract_file(str(sample_file))
            pattern_text = analyze_pattern(
                doc_type, content, sample_file.name,
                provider=llm_provider, model=model,
            )
            save_pattern(doc_type, pattern_text, label, provider, resolved_model, base_dir)
            console.print(f"  [green]✅ 패턴 생성: {label}[/green]")

        # 변환
        experiment_id = make_experiment_id(label, mode, provider, resolved_model)
        all_files = extract_all_from_dir(str(type_dir))

        pattern = None
        if mode == "llm":
            pattern = load_pattern(doc_type, label, base_dir)

        for file_name, file_content in all_files.items():
            if mode == "rule":
                md = convert_by_rule(doc_type, file_content)
            elif mode == "hybrid":
                rule_md = convert_by_rule(doc_type, file_content)
                md = review_md(doc_type, rule_md, file_name, provider=llm_provider, model=model)
            else:
                md = convert_to_md(doc_type, file_content, pattern, file_name, provider=llm_provider, model=model)

            save_md_output(doc_type, file_name, md, experiment_id, base_dir)
            console.print(f"  [green]✅ 변환:[/green] {file_name} ({mode})")

    t = token_tracker.summary()
    console.print(f"\n[bold green]🎉 완료![/bold green]  실험 라벨: {label}")
    if t["calls"] > 0:
        console.print(f"📊 토큰 사용량: 입력 {t['total_input']:,} + 출력 {t['total_output']:,} = [bold]{t['total_tokens']:,}[/bold] ({t['calls']}회 호출)")


if __name__ == "__main__":
    app()
