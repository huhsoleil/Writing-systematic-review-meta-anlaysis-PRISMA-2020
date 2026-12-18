# Writing systematic review / meta-analysis according to PRISMA 2020

PRISMA 2020에 따라 체계적 문헌고찰·메타분석 원고를 작성하는 Agent Skill입니다. JACS (Journal of Acute Care Surgery) 편집위원회 SR/MA 워크숍(2026년 12월 19일)을 위해 만들었으며, 연자는 허선(huhsoleil)입니다.

An Agent Skill that writes a systematic review / meta-analysis manuscript according to PRISMA 2020 in the JACS template, for Claude (Cowork, Claude Code) and Antigravity IDE.

## 설치

```bash
npx skills add https://github.com/huhsoleil/Writing-systematic-review-meta-anlaysis-PRISMA-2020 --skill prisma-srma-writer
```

또는 `skills/prisma-srma-writer` 폴더를 내려받아 사용하는 도구의 skill 폴더에 넣으십시오.

필요 환경: Python 3.9 이상(추가 패키지 불필요), 메타분석에는 R 4.x와 `meta` 패키지가 필요합니다.

## 사용 방법

작업 폴더(예: `JACS_SRMA`)를 열고 에이전트 창에 연구 목적을 적습니다.

```
prisma-srma-writer skill을 사용해 다음 목적의 체계적 문헌고찰과 메타분석 원고를 JACS 양식으로 작성해 줘.
목적: 외과계 중환자실의 불응성 패혈성 쇼크 환자에서 corticosteroid 투여가 28일 사망률을 낮추는지 평가한다.
이메일: my.name@hospital.ac.kr
```

Skill이 하는 일은 다음과 같습니다.

1. 목적을 PICO, 선정기준, 결과변수, 비뚤림위험 도구로 정리하고 연구자 확인을 받습니다.
2. PubMed, PubMed Central, KoreaMed, Crossref를 검색하고 **원문을 구할 수 있는 문헌만** 선별 대상으로 남깁니다. 검색식, 검색일, 검색 건수는 모두 기록합니다(PRISMA 항목 6, 7).
3. 제목·초록 선별과 원문 선별을 제안하면 연구자가 확인합니다.
4. PMC 원문을 내려받고 나머지 원문은 내려받을 목록을 만듭니다.
5. PRISMA 2020 흐름도(Fig. 1), 검색식 보충표(Table S1), Study selection 문단을 만듭니다. 숫자가 맞지 않으면 진행하지 않습니다.
6. 자료 추출표와 비뚤림위험 평가표 초안을 만들면 연구자가 원문과 대조해 확인합니다.
7. R로 무작위효과 메타분석을 실행합니다(forest plot, funnel plot, 이질성, 민감도 분석, 하위군 분석). 연구자가 직접 실행한 R 출력물을 써도 됩니다.
8. Introduction과 Discussion의 참고문헌은 가능한 한 **최근 5년 이내** 문헌으로 찾습니다. 수집한 논문(포함 연구) 목록과 참고문헌 목록은 서로 다를 수 있습니다.
9. `JACS_PRISMA_template.md` 순서대로 원고를 작성합니다.
10. JACS 규정과 PRISMA 27개 항목, 참고문헌 실재 여부를 점검하고 PRISMA checklist(Material S1)를 채웁니다.

### 나중에 다른 데이터베이스 결과 추가

Embase, Cochrane CENTRAL, Scopus, Web of Science, KMbase, RISS 등에서 내보낸 RIS, NBIB, CSV 파일을 합칠 수 있습니다. 중복은 제거되고 검색 기록과 흐름도 숫자는 자동으로 갱신됩니다.

```bash
python scripts/srma_search.py import work/ embase.ris --source Embase --query "검색식 그대로" --date 2027-01-10 --hits 512
```

## 구성

```
skills/prisma-srma-writer/
├── SKILL.md                     작업 순서와 규칙
├── references/                  JACS 양식, PRISMA 2020 checklist, E&E 핵심 요소, 검색·작성 지침
├── scripts/                     검색·원문·흐름도·메타분석·원고 점검·참고문헌 검증 스크립트
├── assets/                      검색 계획, 추출표, 연구 특성표, RoB 2, GRADE 양식
└── tests/                       오프라인 시험(python tests/test_offline.py)
```

## 주의

- AI의 제안은 결정이 아닙니다. 선별, 자료 추출, 비뚤림위험, 근거 확실성 평가는 두 명의 연구자가 확인해야 합니다.
- 원고에는 AI 사용 사실을 밝히고(Methods와 Acknowledgments), 저자는 ICMJE 저자 기준을 따릅니다.
- 원문을 구할 수 있는 문헌으로 제한한 것은 이용 가능성 비뚤림(availability bias)의 원인이 되므로 Limitations에 적어야 합니다.
- KoreaMed는 공개 API가 없어 공개 검색 화면을 사용합니다. 검색 건수를 과도하게 늘리지 마십시오.

## 참고한 skill과 자료

- kalarislabs/research-agent-skills `systematic-review-prisma` (MIT): 단계 구성, 검색 기록과 흐름도 산술 검증 개념
- aperivue/medsci-skills `meta-analysis` (MIT): 메타분석 유형별 도구·모형 선택, R 템플릿 구성
- 두 저장소의 코드는 복사하지 않았으며, 이 skill의 스크립트는 새로 작성했습니다.
- Page MJ, et al. The PRISMA 2020 statement. BMJ 2021;372:n71. https://doi.org/10.1136/bmj.n71
- Page MJ, et al. PRISMA 2020 explanation and elaboration. BMJ 2021;372:n160. https://doi.org/10.1136/bmj.n160
- PRISMA 2020 checklist와 E&E 발췌는 CC BY 4.0에 따라 출처를 밝혀 수록했습니다. JACS 양식은 JACS 편집위원회 자료입니다.

## License

Skill text and scripts: CC0 1.0 (see LICENSE). Bundled PRISMA 2020 checklists and the extracted E&E elements: CC BY 4.0, © the PRISMA 2020 authors.
