"""
main.py
POC-2 CLI 진입점.

사용법:
    # 슬라이드 이미지 렌더링만
    python -m poc2.main render -i design.pptx -o poc2_output/images/

    # VLM으로 UI 분석 (POC-1 MD + VLM 병합)
    python -m poc2.main analyze -i design.pptx --poc1-md experiments/ui_design/outputs/xxx/ -o poc2_output/

    # 샘플 테스트 (최대 N개 화면만)
    python -m poc2.main analyze -i design.pptx --poc1-md ... -o poc2_output/ --max-screens 5
"""

import typer
from pathlib import Path
from dotenv import load_dotenv
from rich.console import Console
from rich.table import Table

from poc1.llm_client import LLMProvider, check_api_key, token_tracker

load_dotenv()

app = typer.Typer(help="POC-2: VLM UI 분석 & RAG MD 생성 CLI")
console = Console()

PROVIDERS = [p.value for p in LLMProvider if p != LLMProvider.ANTHROPIC]


# ─────────────────────────────────────────────
# 1. render: pptx → 슬라이드 이미지
# ─────────────────────────────────────────────
@app.command()
def render(
    input: str = typer.Option(..., "--input", "-i", help="pptx 파일 경로"),
    output: str = typer.Option("poc2_output/images", "--output", "-o", help="이미지 출력 디렉토리"),
):
    """pptx 슬라이드를 이미지(PNG)로 렌더링합니다."""
    from poc2.slide_renderer import render_slides

    console.print(f"\n[bold cyan]🖼️  슬라이드 렌더링:[/bold cyan] {input}")

    try:
        result = render_slides(input, output)
        total = sum(len(v) for v in result.values())
        console.print(f"[green]✅ {total}개 이미지 생성:[/green] {output}/")
    except RuntimeError as e:
        console.print(f"[red]❌ {e}[/red]")
        raise typer.Exit(1)


# ─────────────────────────────────────────────
# 2. analyze: VLM UI 분석 + POC-1 MD 병합
# ─────────────────────────────────────────────
@app.command()
def analyze(
    input: str = typer.Option(..., "--input", "-i", help="pptx 파일 경로"),
    poc1_md: str = typer.Option(..., "--poc1-md", help="POC-1 화면별 MD 디렉토리"),
    output: str = typer.Option("poc2_output", "--output", "-o", help="최종 MD 출력 디렉토리"),
    provider: str = typer.Option("azure_openai", "--provider", "-p", help=f"VLM 프로바이더: {PROVIDERS}"),
    model: str = typer.Option(None, "--model", help="VLM 모델명"),
    max_screens: int = typer.Option(None, "--max-screens", help="최대 처리 화면 수 (테스트용)"),
):
    """VLM으로 UI 컴포넌트를 분석하고 POC-1 MD와 병합합니다."""
    from poc2.ui_analyzer import process_ui_design

    llm_provider = LLMProvider(provider)
    _check_vlm_provider(llm_provider)
    token_tracker.reset()

    console.print(f"\n[bold cyan]🔍 POC-2 VLM UI 분석[/bold cyan]")
    console.print(f"  입력: {input}")
    console.print(f"  POC-1 MD: {poc1_md}")
    console.print(f"  프로바이더: {provider}")
    if max_screens:
        console.print(f"  최대 화면: {max_screens}개")
    console.print()

    results = process_ui_design(
        pptx_path=input,
        poc1_md_dir=poc1_md,
        output_dir=output,
        provider=llm_provider,
        model=model,
        max_screens=max_screens,
    )

    # 결과 출력
    console.print(f"\n[bold green]✅ 완료[/bold green]")
    console.print(f"  성공: {len(results['success'])}개")
    console.print(f"  실패: {len(results['failed'])}개")
    console.print(f"  건너뜀: {len(results['skipped'])}개")
    console.print(f"  출력: {output}/")

    t = token_tracker.summary()
    if t["calls"] > 0:
        console.print(f"  📊 토큰: 입력 {t['total_input']:,} + 출력 {t['total_output']:,} = [bold]{t['total_tokens']:,}[/bold] ({t['calls']}회)")


# ─────────────────────────────────────────────
# 3. test-vlm: 단일 이미지로 VLM 테스트
# ─────────────────────────────────────────────
@app.command(name="test-vlm")
def test_vlm(
    image: str = typer.Option(..., "--image", "-i", help="테스트할 이미지 경로"),
    provider: str = typer.Option("azure_openai", "--provider", "-p", help=f"VLM 프로바이더: {PROVIDERS}"),
    model: str = typer.Option(None, "--model", help="VLM 모델명"),
):
    """단일 이미지로 VLM 응답을 테스트합니다."""
    from poc2.vlm_client import call_vlm

    llm_provider = LLMProvider(provider)
    _check_vlm_provider(llm_provider)
    token_tracker.reset()

    console.print(f"\n[bold cyan]🧪 VLM 테스트:[/bold cyan] {image}")
    console.print(f"  프로바이더: {provider}")

    result = call_vlm(provider=llm_provider, image_path=image, model=model)

    console.print(f"\n[dim]{'─' * 50}[/dim]")
    console.print(result)

    t = token_tracker.summary()
    if t["calls"] > 0:
        console.print(f"\n📊 토큰: 입력 {t['total_input']:,} + 출력 {t['total_output']:,} = {t['total_tokens']:,}")


def _check_vlm_provider(provider: LLMProvider):
    if provider == LLMProvider.ANTHROPIC:
        console.print("[red]Anthropic은 VLM을 직접 지원하지 않습니다. azure_openai/ollama/vllm을 사용하세요.[/red]")
        raise typer.Exit(1)
    ok, msg = check_api_key(provider)
    if not ok:
        console.print(f"[red]{msg}[/red]")
        raise typer.Exit(1)


if __name__ == "__main__":
    app()
