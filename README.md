# POC-1: 산출물 패턴 분석 & MD 생성

## 빠른 시작

### 1. 설치
```bash
cd poc1_project
python -m venv .venv
source .venv/bin/activate      # macOS
pip install -r requirements.txt
```

### 2. API 키 설정
```bash
cp .env.example .env
# .env 파일을 열어 ANTHROPIC_API_KEY 입력
```

### 3. 샘플 파일 배치
```
samples/
  ui_design/       ← 화면설계서 샘플 파일 (.xlsx 또는 .pptx)
  program_design/  ← 프로그램설계서 샘플 파일 (.xlsx 또는 .docx)
  menu/            ← 메뉴목록 샘플 파일 (.xlsx)
```

### 4. 실행

**단계별 실행 (권장 — POC 검증용)**
```bash
# 화면설계서 패턴 분석
python -m poc1.main analyze --type ui_design --sample samples/ui_design/sample.xlsx

# 패턴 확인 후 전체 변환
python -m poc1.main convert --type ui_design --input samples/ui_design/

# 프로그램설계서
python -m poc1.main analyze --type program_design --sample samples/program_design/sample.docx
python -m poc1.main convert --type program_design --input samples/program_design/

# 메뉴목록
python -m poc1.main analyze --type menu --sample samples/menu/menu.xlsx
python -m poc1.main convert --type menu --input samples/menu/
```

**전체 자동 실행**
```bash
python -m poc1.main run-all --samples-dir samples/
```

**통합 MD 파일로 저장 (개별 파일 대신)**
```bash
python -m poc1.main convert --type ui_design --input samples/ui_design/ --unified
```

## 출력 결과
```
patterns/
  ui_design_pattern.md        ← 화면설계서 MD 패턴 템플릿
  program_design_pattern.md   ← 프로그램설계서 MD 패턴 템플릿
  menu_pattern.md             ← 메뉴목록 MD 패턴 템플릿

outputs/
  ui_design/
    화면설계서_v1.md
    ...
  program_design/
    프로그램설계서_v1.md
  menu/
    메뉴목록.md
```

## 핵심 결정 사항 (POC 후 결정)
- **MD 파일 구조**: 화면ID별 개별 파일 vs 전체 통합
  - 개별: `--unified` 옵션 미사용 (기본값)
  - 통합: `--unified` 옵션 사용
  - → patterns/ 결과를 보고 RAG 검색 품질 비교 후 결정
