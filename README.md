# 조경 낙찰 영업 보드

나라장터 입찰공고·낙찰정보 중 조경 면허(조경식재·시설물공사업, 조경공사업, 조경 설계) 건과 공고명에 조경이 들어간 건을 모아, 업체가 정해지는 시점에 맞춰 영업할 곳을 보여주는 사이트입니다.

- `site/` 사이트 (index.html, data.json)
- `scripts/collect.py` 수집 스크립트 (공공데이터포털 조달청 API)
- `.github/workflows/update.yml` 매일 06:42(한국 시간)에 수집하고 사이트를 갱신
- `data` 브랜치: 최신 보관 자료 한 벌 (매일 덮어씀)

## 설정
1. Settings → Secrets and variables → Actions → New repository secret: 이름 `G2B_KEY`, 값은 공공데이터포털 일반 인증키
2. Settings → Pages → Build and deployment → Source: **GitHub Actions**
3. Actions 탭 → "매일 나라장터 데이터 갱신" → Run workflow (바로 한 번 실행)

인증키를 바꾸면 `G2B_KEY` 비밀값만 고치면 됩니다.

사이트: https://dwho0303.github.io/jogyeong-sales/
