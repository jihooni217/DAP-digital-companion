# 디지털 동행 — 팀 거제야허 (DAP 2026-2)

스마트폰 화면 안내 AI가 얼마나 정확한지 재고, 틀릴 것 같으면 안내를 멈추는 시제품 「한 걸음」을 만든다.

대구대학교 2026-2학기 문제해결형 답(DAP) / AI·디지털 영역 · 지도교수 (컴퓨터소프트웨어)

**시제품은 두 단계다.** 웹 시제품(`prototype/`, 태그 `web-prototype`)이 초기 버전이고, 이를 안드로이드 앱과 윈도우 프로그램으로 발전시킨 것이 `hangeoreum-app/` (태그 `app-0.5.2` ~ `app-0.6.3`)이다. 버전별 차이와 실행 방법은 [hangeoreum-app/README.md](hangeoreum-app/README.md)에 있다. 아래 안내는 웹 시제품 기준이다.

---

**아래 명령어를 순서대로 복사해서 PowerShell 에 붙여 넣으면 된다.** (윈도우 기준)

- **PowerShell 여는 법**: 윈도우 **시작** 버튼 → `powershell` 입력 → **Enter**
- **붙여 넣기**: 명령어 상자 오른쪽 위의 복사 버튼 → PowerShell 창에서 **마우스 오른쪽 클릭** (또는 Ctrl+V) → **Enter**
- 막히면 단톡방에 **몇 번에서 어떤 글자가 나왔는지** 화면 사진과 함께 올린다 (API 키가 보이는 화면은 올리지 않는다)

| 번호 | 내용 | 언제 |
|---|---|---|
| 0 | GitHub 가입, 초대 받기 | 처음 한 번 |
| 1 | 설치하고 내려받기, API 키 넣기 | 처음 한 번 |
| 2 | 시제품 켜기 | 쓸 때마다 |
| 3 | 파일 올리기 | 화면·라벨링 올릴 때 |
| 4 | 올리면 안 되는 것 | **모두 꼭 읽기** |
| 5 | 이런 글자가 나오면 (막혔을 때) | 막혔을 때 |

---

## 0. GitHub 가입, 초대 받기 (처음 한 번)

1. https://github.com → **Sign up** 으로 가입한다 (이메일 → 비밀번호 → 아이디 → 이메일로 온 숫자 코드). 요금제는 **Free**
2. 내 **아이디**를 팀장에게 알려 준다
3. 초대 메일의 **View invitation** → **Accept invitation** (7일 안에.
   메일이 없으면 로그인한 채로 https://github.com/jihooni217/DAP-digital-companion/invitations )

## 1. 설치하고 내려받기, API 키 넣기 (처음 한 번)

### 1-1. 프로그램 설치 (git, 파이썬)

```powershell
winget install -e --id Git.Git
winget install -e --id Python.Python.3.13
```

약관 동의를 물으면 `Y` → Enter. 설치 창이 뜨면 **예**. 끝나면 **PowerShell 창을 닫고 새로 연다** (새 창부터 설치한 것이 잡힌다).

### 1-2. 내 이름 등록 (올릴 때 누가 올렸는지 남는다)

`홍길동` 과 이메일을 **내 것으로 바꿔서** 붙여 넣는다.

```powershell
git config --global user.name "홍길동"
git config --global user.email "GitHub에가입한이메일@example.com"
```

### 1-3. 팀 폴더 내려받기

```powershell
cd $HOME
git clone https://github.com/jihooni217/DAP-digital-companion.git
```

- 처음이면 **GitHub 로그인 창**이 뜬다 → **Sign in with your browser** → 브라우저에서 **Authorize** (허용)
- 내 컴퓨터의 `C:\Users\내이름\DAP-digital-companion` 폴더에 받아진다

### 1-4. API 키 넣기

API 키는 시제품이 Google AI(Gemini)를 부를 때 쓰는 **AI용 비밀번호**다. **각자 자기 Google 계정으로 무료로 만든다.**

1. https://aistudio.google.com 에 내 Google 계정으로 로그인 → **Get API key** → **Create API key** → **복사**
2. 아래를 붙여 넣고 Enter → `API 키를 붙여 넣고 Enter` 가 나오면 **복사한 키를 붙여 넣고** Enter

```powershell
$k = Read-Host "API 키를 붙여 넣고 Enter"; [Environment]::SetEnvironmentVariable("MODEL_B_API_KEY", $k.Trim(), "User"); Remove-Variable k
```

3. **PowerShell 창을 닫고 새로 연다**

**지킬 것**
- 키는 **비밀번호와 같다.** 단톡방, 카톡, 메일, 이 GitHub, 스크린샷 **어디에도 올리지 않는다**. 보였으면 AI Studio에서 지우고 새로 만든다
- **결제 설정(Billing)은 켜지 않는다** (팀 방침: 비용을 쓰지 않는다)
- 무료 한도: 안내 하루 500회, 목소리 하루 10회. 한국 시간 오후 5시에 다시 찬다

## 2. 시제품 켜기 (쓸 때마다)

```powershell
cd $HOME\DAP-digital-companion
git pull
py prototype\server.py --lan --open
```

- `git pull` 은 팀 폴더의 **새 내용을 받아 오는** 명령이다. 켤 때마다 같이 하면 늘 최신이다
- 처음 켤 때 **Windows 보안 경고(방화벽)** 가 뜨면 **개인 네트워크** 만 체크하고 **허용**
- 노트북 브라우저에 「한 걸음」이 열리고, 창에 `====` 사이로 **휴대폰에서 열 주소**가 나온다 (예: `http://192.168.0.26:8000`)
- 휴대폰을 노트북과 **같은 와이파이**에 연결하고 그 주소를 연다
- **끄기**: PowerShell 창에서 **Ctrl+C**, 또는 창을 닫는다 (켜 두면 같은 와이파이의 누구나 열 수 있다)
- "API 키가 이 컴퓨터에 없어요"가 나오면 1-4 를 다시 하고 창을 새로 연다

**휴대폰 홈 화면에 아이콘** (다음부터 주소를 안 쳐도 된다. 노트북에서 켜져 있어야 열린다)
- 갤럭시: 크롬 점 세 개 → **홈 화면에 추가** / 삼성 인터넷 메뉴 → **현재 페이지 추가** → **홈 화면**
- 아이폰: 사파리 공유 버튼 → **홈 화면에 추가**
- 창에 "지난번 주소와 달라졌어요"가 나오면 새 주소로 열고 아이콘을 다시 만든다

명령어 대신 더블클릭으로 켜고 싶으면: `C:\Users\내이름\DAP-digital-companion\prototype\한걸음_켜기.bat`

## 3. 파일 올리기 (화면·라벨링 올릴 때)

먼저 올릴 파일을 `C:\Users\내이름\DAP-digital-companion` 안의 알맞은 폴더에 넣는다 (예: 화면은 `data\screens`).
**4번(올리면 안 되는 것)을 먼저 확인한다.**

```powershell
cd $HOME\DAP-digital-companion
git pull
git status
```

`git status` 가 빨간 글씨로 **바뀐 파일 목록**을 보여 준다. 내가 올릴 것만 있는지 확인한다. 그다음 올릴 파일을 적어서:

```powershell
git add data\screens\T03_01.png data\screens\T03_02.png
git commit -m "T03 카카오톡 사진 보내기 화면 2장 (팀원 A)"
git push
```

- `git add` 뒤에는 **올릴 파일 이름**을 적는다 (위는 예시). 폴더째 올리려면 `git add data\screens`
- `git commit -m "..."` 의 따옴표 안에는 **무엇을 했는지 한 줄**을 적는다
- `git push` 가 끝나고 https://github.com/jihooni217/DAP-digital-companion 에서 내 메모가 보이면 성공
- **`git add .` (점 하나로 전부 올리기)는 쓰지 않는다.** 올리면 안 되는 파일이 섞일 수 있다
- `CONFLICT`, `rejected`, `error` 같은 글자가 나오면 더 누르지 말고 화면을 찍어 팀장에게 보낸다
- 같은 파일을 두 사람이 동시에 고치면 꼬인다. 누가 어느 파일을 고칠지 단톡방에서 먼저 나눈다

## 4. 올리면 안 되는 것 (모두 꼭 읽기)

신청서에 약속한 내용이라 **반드시 지킨다.**

- **개인정보가 보이는 화면** — 이름, 전화번호, 계좌번호, 주소, 얼굴이 보이면 **검게 가린 뒤** 올린다
- **API 키**, 비밀번호가 들어간 것
- **학번·서명이 있는 제출 서류** (참가신청서 등)
- **설문 응답 원본**, **4차시 가족 확인 기록 원본** (보고서에는 집계만 쓴다)
- 실제 송금·결제를 한 화면 — 애초에 **송금·결제는 실행하지 않는다.** 그 앞 화면까지만 찍는다
- 내 계정이나 팀 시험용 계정이 아닌 **다른 사람 계정의 화면**

헷갈리면 올리기 전에 단톡방에 먼저 물어본다.

## 5. 이런 글자가 나오면 (막혔을 때)

여기에 없는 글자가 나오면 화면을 찍어 단톡방에 올린다 (API 키가 보이면 가리고).

### 설치·내려받기 (1번)

| 나오는 글자 | 할 일 |
|---|---|
| `winget` ... **인식되지 않습니다** | **Microsoft Store** 를 열고 `앱 설치 관리자` 를 검색 → **업데이트**(또는 받기). 그다음 PowerShell 창을 새로 열고 1-1 을 다시 한다 |
| `git` ... **인식되지 않습니다** / `py` ... **인식되지 않습니다** | PowerShell 창을 **닫고 새로 연다**. 그래도 나오면 1-1 을 다시 한다 |
| `Please tell me who you are` | 1-2 를 하고 다시 한다 |
| `Repository not found` / `Permission denied` / `403` | 초대를 수락했는지 확인한다 (0번). 로그인 창에서 **초대받은 그 계정**으로 로그인했는지도 확인한다 |
| `destination path ... already exists` | 이미 받아져 있다. 2번으로 간다 |

### 시제품 켜기 (2번)

| 나오는 글자 | 할 일 |
|---|---|
| **API 키가 이 컴퓨터에 없어요** | 1-4 를 다시 하고 PowerShell 창을 새로 연다 |
| **자리를 이미 쓰고 있어요** | 다른 창에서 이미 켜져 있다. 그 창을 쓰거나, 닫고 다시 켠다 |
| 화면에 **AI 호출 실패: HTTP 400** 또는 **403** | 키가 잘못 들어갔다. AI Studio 에서 키를 새로 복사해 1-4 를 다시 한다 |
| 화면에 **AI 호출 실패: HTTP 429** | 오늘 무료 한도를 다 썼다. 한국 시간 오후 5시 이후에 다시 한다 |
| **지금은 휴대폰 기본 목소리로 읽어요** | 오류가 아니다. 목소리 한도(하루 10회)를 다 써서 휴대폰 음성으로 대신 읽는 것이다 |

### 노트북에서는 열리는데 휴대폰에서 안 열릴 때

아래를 순서대로 해 본다.

1. **휴대폰과 노트북이 같은 와이파이인지** 확인한다 (휴대폰이 LTE·5G 로 되어 있으면 안 된다)
2. **노트북 와이파이를 「개인 네트워크」로** 바꾼다. 처음 연결한 와이파이는 보통 「공용」이라서 휴대폰을 막는다
   - 윈도우 **설정** → **네트워크 및 인터넷** → **Wi-Fi** → 연결된 와이파이 이름 → **네트워크 프로필 유형** 을 **개인 네트워크** 로
3. 방화벽 창에서 실수로 **취소**를 눌렀다면
   - 윈도우 **시작** → `방화벽` 입력 → **Windows Defender 방화벽을 통해 앱 허용** → **설정 변경** → `Python` 줄의 **개인** 칸 체크 → **확인**
4. **학교·카페 와이파이**는 같은 와이파이끼리도 기기 사이 접속을 막는 경우가 많다. 그러면 **휴대폰 핫스팟**을 쓴다
   - 휴대폰에서 핫스팟을 켠다 (갤럭시: **설정** → **연결** → **모바일 핫스팟 및 테더링** → **모바일 핫스팟** / 아이폰: **설정** → **개인용 핫스팟**)
   - 노트북 와이파이 목록에서 **내 휴대폰 이름**을 골라 연결한다 → 위 2번처럼 **개인 네트워크** 로 바꾼다
   - PowerShell 에서 Ctrl+C 로 껐다가 다시 켠다 → **새로 나온 주소**를 휴대폰에서 연다 (와이파이가 바뀌면 주소도 바뀐다)
   - 화면 사진을 올릴 때 휴대폰 데이터가 조금 쓰인다

### 받기·올리기 (2번의 `git pull`, 3번)

| 나오는 글자 | 할 일 |
|---|---|
| `Your local changes ... would be overwritten` | 내 컴퓨터에서 고친 파일이 팀 폴더의 새 내용과 겹친다. 더 하지 말고 화면을 찍어 팀장에게 보낸다 |
| `git push` 에서 `rejected` | 그사이 다른 팀원이 올렸다. `git pull` 을 한 번 하고 `git push` 를 다시 한다 |
| `CONFLICT` | 두 사람이 같은 곳을 고쳤다. 더 하지 말고 화면을 찍어 팀장에게 보낸다 |
| `nothing to commit` | 바뀐 파일이 없다. 파일을 팀 폴더(`C:\Users\내이름\DAP-digital-companion`) 안에 넣었는지 확인한다 |
| `pathspec ... did not match any files` | `git add` 뒤에 적은 파일 이름이 틀렸다. `git status` 에 나온 이름을 그대로 적는다 |

---

## 자료 읽기

설치 없이 이 웹 화면에서 폴더·파일 이름을 누르면 내용이 보인다.

| 보고 싶은 것 | 파일 |
|---|---|
| 회의록 | `docs/1차시_회의록.md` |
| 회의 밖에서 정한 것과 그 이유 | `docs/회의_사이_기록.md` |
| 설문 결과 | `docs/설문_결과.md` |
| 화면 찍는 법 | `docs/화면_수집_안내서.md` |
| 라벨링 하는 법 | `data/LABELING.md` |
| 측정할 과업 목록 | `data/tasks.csv` |
| 시제품 자세한 설명 | `prototype/README.md` |
| 프로젝트에서 꼭 지킬 것 | `CLAUDE.md` |

## 개발용 참고

### 폴더

```
CLAUDE.md          프로젝트 맥락과 지킬 것 — Claude Code가 먼저 읽는다
data/
  tasks.csv        측정할 과업 목록
  steps.csv        과업별 정답 경로 (두 명이 따로 라벨링한 뒤 확정)
  screens/         스크린샷 — 개인정보 가린 것만
  LABELING.md      라벨링·채점 지침
src/
  models.py        모델 호출 어댑터 (여기만 API를 안다). 모델 2종은 1차시에 정함
  run_eval.py      정답 경로를 따라가며 응답 수집
  score.py         채점 결과 집계
prototype/         시제품 「한 걸음」 (prototype/README.md)
survey/            사전 설문 페이지 (결과 요약은 docs/설문_결과.md)
results/           실행별 결과 (덮어쓰지 않고 쌓음)
docs/              회의록, 회의 사이 기록, 설문 결과, 보고서 메모
```

### 흐름

1. `data/tasks.csv` 에 측정할 과업을 정한다 (1·2차시)
2. 스크린샷을 찍어 `data/screens/` 에 넣고 `steps.csv` 에 정답 경로를 라벨링한다 (2차시)
3. `run_eval.py` 로 모델 2종의 응답을 모으고, 사람이 0/1 채점을 넣는다
4. `score.py` 로 집계하고 Safety Gate 기준을 정한다 (3차시)
5. 시제품 「한 걸음」으로 가족·지인 3~5명 확인 (4차시)

**만드는 것보다 재는 것이 먼저다.** 정확도가 낮게 나와도 그 자체가 결과물이다.

### 측정 명령어

```powershell
py -m pip install pandas
py src\score.py data\results_sample.csv     # 샘플 집계
py src\run_eval.py --model echo --run demo  # 가짜 모델로 파이프라인 확인 (API 키 필요 없음)
```
