"""
main.py
POC-3 CLI - 노이즈 정제 & RAG 최종 산출물 생성.

사용법:
    python -m poc3.main clean -i poc2_output/final/ -o poc3_output/
    python -m poc3.main stats -i poc3_output/
"""

import json
import typer
from pathlib import Path
from rich.console import Console
from rich.table import Table

from poc3.cleaner import clean_directory, clean_md, extract_screen_references

app = typer.Typer(help="POC-3: 노이즈 정제 & RAG 최종 MD 생성 CLI")
console = Console()


@app.command()
def clean(
    input: str = typer.Option(..., "--input", "-i", help="POC-2 출력 디렉토리"),
    output: str = typer.Option("poc3_output", "--output", "-o", help="정제된 MD 출력 디렉토리"),
):
    """POC-2 산출물 MD를 정제하여 RAG용 최종 MD를 생성합니다."""
    console.print(f"\n[bold cyan]🧹 POC-3 노이즈 정제[/bold cyan]")
    console.print(f"  입력: {input}")
    console.print(f"  출력: {output}\n")

    results = clean_directory(input, output)

    console.print(f"[bold green]✅ 완료[/bold green]")
    console.print(f"  처리 파일: {results['total']}개")
    console.print(f"  노이즈 제거: {results['noise_removed']}줄")
    console.print(f"  연관 화면 추가: {results['refs_added']}개 파일")


@app.command()
def stats(
    input: str = typer.Option(..., "--input", "-i", help="정제된 MD 디렉토리"),
):
    """정제된 MD 파일의 품질 통계를 출력합니다."""
    import re, os

    in_path = Path(input)
    total = 0
    has_구성 = 0
    has_처리 = 0
    has_기능 = 0
    has_이벤트 = 0
    has_vlm = 0
    has_refs = 0
    total_lines = 0
    proc_noise = 0
    proc_valid = 0

    for f in sorted(in_path.glob("UI-*.md")):
        total += 1
        content = f.read_text(encoding='utf-8')
        total_lines += len(content.splitlines())

        if '## 구성' in content: has_구성 += 1
        if '### 처리절차' in content: has_처리 += 1
        if '## 화면 기능 정의' in content: has_기능 += 1
        if '## 화면 이벤트 정의' in content: has_이벤트 += 1
        if '## UI 컴포넌트 (VLM 추출)' in content: has_vlm += 1
        if '## 연관 화면' in content: has_refs += 1

        # 처리절차 노이즈 잔존 체크
        m = re.search(r'### 처리절차\n(.*?)(?=\n### |\n## |\Z)', content, re.DOTALL)
        if m:
            for line in m.group(1).splitlines():
                s = line.strip()
                if s.startswith('- '):
                    proc_valid += 1

    table = Table(title=f"📊 POC-3 품질 통계 ({input})")
    table.add_column("항목", style="cyan")
    table.add_column("값", justify="right")
    table.add_column("비율", justify="right")

    table.add_row("총 화면", str(total), "")
    table.add_row("평균 줄 수", str(total_lines // total if total else 0), "")
    table.add_row("구성 있음", str(has_구성), f"{has_구성*100//total}%")
    table.add_row("처리절차 있음", str(has_처리), f"{has_처리*100//total}%")
    table.add_row("기능정의 있음", str(has_기능), f"{has_기능*100//total}%")
    table.add_row("이벤트 있음", str(has_이벤트), f"{has_이벤트*100//total}%")
    table.add_row("VLM 컴포넌트 있음", str(has_vlm), f"{has_vlm*100//total}%")
    table.add_row("연관 화면 있음", str(has_refs), f"{has_refs*100//total}%")
    table.add_row("처리절차 유효 라인", str(proc_valid), "")

    console.print(table)


if __name__ == "__main__":
    app()
