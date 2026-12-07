# dbmeter

마이크 입력으로 음압 레벨(dB SPL)을 실시간 측정하는 데스크톱 소음 측정기.
개발 규칙과 설계는 [CLAUDE.md](CLAUDE.md)를 따른다.

```bash
uv sync
uv run dbmeter devices        # 입력 장치 목록
uv run dbmeter cli            # 터미널 측정
uv run dbmeter gui            # GUI
uv run pytest                 # 테스트 (hardware 제외)
```

보정 전 기본 오프셋은 120 dB(디지털 RMS 1.0 = 120 dB SPL)이다. 실제 값과 맞추려면
`--offset-db` 옵션이나 `DBMETER_OFFSET_DB` 환경 변수로 조정한다. 정식 보정 기능은 Phase 2에서 제공한다.
