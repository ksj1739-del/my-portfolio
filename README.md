# 스마트스토어 건강기능식품 프로젝트

네이버 스마트스토어 건강기능식품 판매 검토용 저장소. 조사·전략 문서는 Claude Docs의 "스마트스토어 건강기능식품 전략 노트"에 누적하고, 이 저장소에는 자동 수집 코드와 수집 결과를 둔다.

## 구성
| 경로 | 내용 |
| --- | --- |
| `config/shopping_insight.json` | 수집할 분야(최대 3개씩)와 검색어(최대 5개씩) |
| `scripts/collect_shopping_insight.py` | 네이버 쇼핑인사이트 API 호출, 결과 저장 (표준 라이브러리만 사용) |
| `.github/workflows/shopping-insight.yml` | 매일 20:17 KST 수집 후 결과 커밋 |
| `data/shopping-insight/latest.md` | 최신 요약 (일일 예약 작업이 읽는 파일) |
| `data/shopping-insight/raw/YYYYMMDD.json` | 날짜별 요청·응답 원본 |

## 처음 설정
1. NAVER API HUB에서 쇼핑인사이트 API 키를 발급한다. 기존 네이버 개발자센터 키가 있으면 그것도 쓸 수 있다.
2. GitHub 저장소 Settings → Secrets and variables → Actions → New repository secret 에 등록한다.
   - API HUB 키: `NAVER_HUB_KEY_ID`, `NAVER_HUB_KEY`
   - 개발자센터 키: `NAVER_CLIENT_ID`, `NAVER_CLIENT_SECRET`
3. Actions 탭 → "쇼핑인사이트 수집" → Run workflow 로 한 번 실행해 `latest.md`가 생기는지 확인한다.

## 주의
- 값은 요청마다 조회 구간 최댓값을 100으로 둔 상대값이다. 실제 검색 횟수가 아니고, 같은 요청 안의 항목끼리만 비교할 수 있다.
- 미확인 사항: API HUB의 검색어 조회 경로(`/shopping/v1/category/keywords`로 가정)와 요청 본문 형식은 공식 문서 원문을 열람하지 못해 기존 데이터랩 API 형식을 따랐다. 첫 실행이 404나 400으로 실패하면 문서를 확인한 뒤, 워크플로 파일의 "수집" 단계 `env`에 `NAVER_HUB_KEYWORDS_PATH`(분야 조회는 `NAVER_HUB_CATEGORIES_PATH`)를 추가해 경로를 바꾼다.
- 미확인 사항: 건강식품 분야 코드 `50000023`. 네이버쇼핑에서 건강식품 카테고리를 열었을 때 주소의 `cat_id` 값으로 확인한다.

## 로컬 시험 (네트워크 없이)
```bash
python scripts/collect_shopping_insight.py --fixture 응답예시.json --out /tmp/out
```
