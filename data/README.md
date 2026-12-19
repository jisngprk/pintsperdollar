# 데이터 스키마

`products.csv` 한 행 = 모델 1개(스펙 전용). 가격은 `prices.csv`에 모델×지역 1행으로 분리한다
(2026-12-19 지역별 링크 분리 0단계). 파생 지표는 빌드 시 계산한다.

## 파생 지표
- $/DOE 파인트 = prices.csv의 us 행 price ÷ doe_pints (휴대용 DOE 65°F/60%RH, 전집 DOE 73°F/60%RH)
- $/AHAM 파인트 = price ÷ aham_pints (80°F/60%RH). DOE 미공개 모델만 이 지표로 랭킹하고 DOE 랭킹 뒤에 둔다. AHAM→DOE 환산 추정 금지.
- 마케팅 괴리 = marketing_pints ÷ (doe_pints 또는 aham_pints)

## 입력 규칙
- prices.csv: `model_id,region,currency,price,price_source,price_url,price_checked_at,in_stock,affiliate_url,awin_mid,local_model_name,spec_note,notes`.
  region은 소문자 국가 코드(us/de/uk/fr/nl/ca/au/es/it), 현재 공개 지역은 us뿐이다.
  비미국 행을 추가해도 미국 가격·링크는 건드리지 않는다. 유럽·영국 가격은 VAT 포함 표시가 그대로 기록.
  유럽 제습기는 DOE 파인트가 아니라 L/day가 표준이라, 지역 확장 시 스펙 컬럼 추가가 선행돼야 한다.
- price는 제조사 공식 스토어 가격만. Amazon·리테일러 가격 금지.
- price_checked_at ISO 8601. 신선도 규칙은 지역 오퍼별로 독립 적용: 72시간 경과 stale 배지, 7일 경과 가격·파생지표 숨김.
- 스펙은 제조사 발표값/ENERGY STAR 인증값만. 모르는 값은 비운다.
- affiliate_url은 해당 지역 제휴 승인 후에만 채우고 awin_mid를 함께 기록한다. 그 전에는 비움(price_url로 연결).
- 가격 확인 불가 모델은 prices.csv 행을 만들지 않고 products.csv notes에 사유 기록.
- IEF 열에는 DOE IEF를, 제조사 COP만 있으면 COP를 넣고 notes에 명시한다.
