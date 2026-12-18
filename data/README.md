# 데이터 스키마

`products.csv` 한 행 = 모델 1개. 파생 지표는 빌드 시 계산한다.

## 파생 지표
- $/DOE 파인트 = price_usd ÷ doe_pints (휴대용 DOE 65°F/60%RH, 전집 DOE 73°F/60%RH)
- $/AHAM 파인트 = price_usd ÷ aham_pints (80°F/60%RH). DOE 미공개 모델만 이 지표로 랭킹하고 DOE 랭킹 뒤에 둔다. AHAM→DOE 환산 추정 금지.
- 마케팅 괴리 = marketing_pints ÷ (doe_pints 또는 aham_pints)

## 입력 규칙
- price_usd는 제조사 공식 스토어 가격만. Amazon·리테일러 가격 금지.
- price_checked_at ISO 8601. 72시간 경과 stale 배지, 7일 경과 가격·파생지표 숨김.
- 스펙은 제조사 발표값/ENERGY STAR 인증값만. 모르는 값은 비운다.
- affiliate_url은 제휴 승인 후에만 채운다. 그 전에는 비움.
- 가격 확인 불가 모델은 가격 비움 + notes에 사유 기록.
- IEF 열에는 DOE IEF를, 제조사 COP만 있으면 COP를 넣고 notes에 명시한다.
