# watchline

영웅문4(키움 HTS) 차트에 그은 수평선 가격을 읽어 관심종목 CSV에 채워 넣는 PySide6 편집기와,
1선 대비 3선 낙폭을 보여주는 상주 창(HUD). 사용자가 매일 저녁 실제 매매 판단에 쓴다.
기능 설명은 README.md, **왜 그렇게 만들었는지는 docs/decisions.md**에 있다.

사용자와는 한국어로 대화한다. 코드 주석과 문서도 한국어로 쓴다.

## 실행 환경 — 개발과 실행이 다른 곳에서 일어난다

- **개발은 WSL**(이 저장소), **실행은 Windows**다. 두 곳은 GitHub을 거쳐 git으로만 오간다.
- 앱은 Windows에서 `run.bat`, `hud.bat`으로 실행한다. WSL에서 GUI를 띄우지 않는다.
- `C:\KiwoomHero4`(영웅문 작도 파일)는 WSL에 없다. 읽으려 하지 않는다.
- `send2trash`는 WSL에서 부르면 리눅스 휴지통으로 간다. 테스트에서는 반드시 가로챈다.
- Windows PC가 두 대 있고, 같은 기록 파일을 git으로 주고받는다.

## 명령

```bash
uv sync                              # 의존성 설치
uv run pytest -q                     # 전체 테스트 (QT_QPA_PLATFORM 지정 불필요)
uv run ruff check watchline tests    # 린트
```

- `ruff format`을 프로젝트 전체에 돌리지 않는다. 기존 파일 대부분이 포맷 대상이라 diff가 수천 줄 생긴다.
- 새로 만들거나 크게 고친 파일만 포맷한다.

## 구조

- Qt에 의존하지 않는 모듈: `hlines`, `watchlist`, `tagstore`, `kospi`, `gitsync`, `names`,
  `hud_model`, `hud_source`, `config`, `cli`. 계산과 규칙은 여기에 두고 창 없이 테스트한다.
- Qt 모듈: `ui`(편집기), `hud_window`(HUD), `conflict_dialog`, `kospi_dialog`. 그리기만 한다.
- 설정은 `config.py`의 `Settings` 하나뿐이다. 새 설정도 여기에 필드로 추가한다.
  (예외: HUD 창 위치만 `QSettings`에 둔다)

## 인코딩과 형식

- 관심종목 CSV: CP949. 작도 파일 `.cs5`: CP949 INI. 기록 JSON: UTF-8.
- 종목코드는 항상 대문자로 정규화한다. HTS는 파일명에 소문자로 저장한다(`0015n0`).
- 줄바꿈은 `.gitattributes`가 정한다. 직접 바꾸지 않는다.

## 데이터 안전

- **기록 파일 `kospi.json`, `stock_tags.json`, `names.json`을 직접 수정하거나 커밋하지 않는다.**
  실행 PC가 매일 쓰고 `gitsync`가 커밋하는 데이터다. 코드 작업 커밋에 섞으면 안 된다.
- 테스트는 실제 기록 파일에 쓰지 않는다. `tmp_path`와 `dataclasses.replace(cfg, ...)`로
  `tag_store_file`, `names_file`, `kospi_file` 경로를 돌린다.
- git을 쓰는 테스트는 `tmp_path`에 임시 저장소를 만든다. 저장소를 만들 때
  `git -c init.defaultBranch=master`로 기본 브랜치를 못박는다(WSL은 기본값이 main).

## 지키는 결정 (자세한 이유는 docs/decisions.md)

- HUD는 `QFileSystemWatcher`가 아니라 **폴링**으로 작도 폴더를 본다.
- 기록 되돌리기는 `git checkout origin/<브랜치> -- <기록 파일>`이다. **`reset --hard`가 아니다.**
- `names.json`은 캐시지만 `gitsync.TRACKED`에 들어 있어야 한다. 빼면 동기화가 막힌다.
- 동기화는 작업 스레드에서 돈다. 도는 동안 툴바 전체·파일 끌어놓기·창 닫기를 막는다.
- 원본 입력 파일 삭제는 저장 성공 후에만, 저장 대상은 제외하고, 휴지통으로 보낸다.
- HUD는 별도 프로세스다. 편집기의 자식 창으로 바꾸지 않는다.

## 테스트 규칙

- Qt 테스트 파일은 맨 위에서 `os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")`를 둔다.
- `MainWindow`를 닫기 전에 `dirty = False`, `sync_ready = False`로 둔다. 안 하면 닫기 확인창이
  화면 없는 환경에서 떠서 테스트가 영원히 멈춘다.
- 안전장치를 만들면 **일부러 망가뜨려 테스트가 실패하는지 확인한다**(변이 테스트).
  처음 짠 테스트가 아무것도 지키지 못한 경우가 여러 번 있었다.
- 글자 픽셀을 검사할 때는 정확한 색이 아니라 밝기로 본다. 안티에일리어싱 때문이다.
- 모듈이나 테스트 파일을 추가하면 README의 '프로젝트 구조'에 반영한다. `test_readme.py`가 검사한다.

## 파괴적 동작의 UI

되돌릴 수 없거나 데이터를 지우는 버튼은 다음을 모두 지킨다.

- 무엇이 사라지는지 구체적으로 보여주는 확인창 (몇 건이 아니라 어느 파일인지)
- 기본 선택은 '아니오'
- 단축키를 달지 않는다

## 작업 흐름

1. 세션을 시작하면 `git pull`로 최신을 받고 `uv run pytest -q`로 기준선을 확인한다.
   기준선이 깨져 있으면 새 작업보다 그걸 먼저 보고한다.
2. **설계를 먼저 제안하고 승인을 받은 뒤 구현한다.** 바로 코드를 쓰지 않는다.
3. 구현 후 전체 테스트와 ruff를 통과시키고, 무엇을 바꿨는지와 커밋 메시지를 알려준다.
4. 커밋은 사용자가 요청할 때만 한다. push는 사용자가 직접 하거나 명시적으로 요청할 때만.

커밋 메시지는 한 줄 한국어, 접두어를 붙인다: `feat:` `fix:` `perf:` `docs:` `test:`
(`data:`는 앱의 기록 동기화가 쓰는 접두어라 코드 커밋에 쓰지 않는다)

## 금지

- `git reset --hard`, `git push --force`, `git clean` — 기록 데이터와 다른 PC의 이력을 망가뜨린다.
- `git add -A`, `git add .` — 기록 파일이 코드 커밋에 섞인다. 파일을 하나씩 지정한다.
- 위 명령 일부는 `.claude/settings.json`에서도 막아 두었다.
