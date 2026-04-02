# 산출물 자동화 프로젝트

## 프로젝트 목적
IT 프로젝트 산출물(화면설계서, 프로그램설계서, 메뉴목록)을 Markdown으로 변환하고,
개발 소스와 자동 비교하여 누락 기능 및 현행화 대상을 식별하는 시스템.

## 전체 프로세스
| 단계 | 내용 | 환경 | 상태 |
|------|------|------|------|
| Phase 0 | 환경 구성 | - | 완료 |
| POC-1 | 샘플 패턴 분석 → MD 생성 | PUBLIC LLM (Claude API / Azure OpenAI) | **진행 중** |
| POC-2 | MD 임베딩 & RAG 구성 | 폐쇄망 | 대기 |
| POC-3 | 폐쇄망 LLM 비교 & 선정 | 폐쇄망 | 대기 |
| POC-4 | 비교장표 자동 생성 | 폐쇄망 LLM | 대기 |
| Final | 현행화 & 테스트 시나리오 | - | 대기 |

## POC-1 상세 (현재 단계)
퍼블릭 LLM(Claude API 또는 Azure OpenAI)을 활용하여 샘플 산출물의 구조적 패턴을 분석하고,
이를 기반으로 전체 산출물을 Markdown 파일로 변환한다.
`--provider` 옵션으로 LLM 프로바이더를 선택할 수 있다 (기본: `azure_openai`).

### 입력 파일 형식
- 화면설계서: `.xlsx`, `.pptx`
- 프로그램설계서: `.xlsx`, `.docx`
- 메뉴목록: `.xlsx`

### 출력
- `patterns/` : 각 산출물 유형별 MD 템플릿 패턴
- `outputs/`  : 전체 산출물 변환된 MD 파일

## 디렉토리 구조
```
poc1_project/
├── CLAUDE.md              ← 이 파일 (Claude Code가 자동 인식)
├── requirements.txt
├── .env                   ← LLM API 키 설정 (git 제외)
├── poc1/
│   ├── extractor.py       ← xlsx/pptx/docx 파싱
│   ├── llm_client.py      ← LLM 프로바이더 추상화 (anthropic / azure_openai)
│   ├── analyzer.py        ← LLM API 패턴 분석
│   ├── generator.py       ← MD 파일 생성
│   └── main.py            ← CLI 진입점
├── samples/               ← 샘플 산출물 파일 위치
│   ├── ui_design/         ← 화면설계서 샘플
│   ├── program_design/    ← 프로그램설계서 샘플
│   └── menu/              ← 메뉴목록 샘플
├── patterns/              ← 생성된 MD 패턴 템플릿
└── outputs/               ← 변환된 전체 MD 파일
```

## 주요 명령어 (Claude Code에서 사용)
```bash
# 1단계: 패턴 분석 (Azure OpenAI 사용 - 기본)
python -m poc1.main analyze --type ui_design --sample samples/ui_design/sample.xlsx

# 1단계: 패턴 분석 (Anthropic Claude 사용)
python -m poc1.main analyze --type ui_design --sample samples/ui_design/sample.xlsx --provider anthropic

# 2단계: 전체 변환 (패턴 기반으로 전체 산출물 → MD)
python -m poc1.main convert --type ui_design --input full_docs/ --output outputs/

# 전체 자동 실행
python -m poc1.main run-all --samples-dir samples/

# 특정 모델 지정
python -m poc1.main run-all --samples-dir samples/ --provider azure_openai --model gpt-4o
```

## 핵심 결정 사항 (미정)
- [ ] MD 파일 구조: 화면ID별 개별 파일 vs 전체 통합 파일 → POC 결과 기반 결정

## 환경 변수
### Anthropic (--provider anthropic)
- `ANTHROPIC_API_KEY`: Claude API 키

### Azure OpenAI (--provider azure_openai, 기본)
- `AOAI_ENDPOINT`: Azure OpenAI 엔드포인트 URL
- `AOAI_API_KEY`: Azure OpenAI API 키
- `AOAI_API_VERSION`: API 버전 (기본: `2024-10-21`)
- `AOAI_DEPLOY_GPT4O`: 배포 이름 (기본: `gpt-4o`)
