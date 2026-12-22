# sikstack

[English](README.md)

sikstack은 Claude Code용 워크플로입니다. 변경을 요청하면 에이전트가 그것을 **phase**로 정리하고, **slice**로 나누고,
slice마다 따로 executor를 돌리고, 결과를 리뷰합니다. 그런 다음 반영하기 전에 멈추고, 여러분이 직접 확인하기를
기다립니다.

계획, 판정, 결정은 여러분의 컴퓨터에, 저장소의 숨김 폴더 `.sikstack/` 안에 남습니다. 저장소 히스토리에는 들어가지
않습니다.

## 설치

**필요한 것:** 로그인한 Claude Code, `git`, `python3` 3.8 이상. 서버도, 키도, Docker도 필요 없습니다. **비용:** 쓰고
있는 Claude 요금제로 실행되며, phase 하나에 에이전트 여럿이 일합니다. sikstack.com은 무료입니다.

Claude Code에서:

    /plugin marketplace add sikstack/sikstack
    /plugin install sikstack@sikstack
    /sikstack:setup

설치할 때 "1 userConfig option not yet set"이 나오면, 그것은 선택 항목인 이메일입니다. 건너뛰면 됩니다.
`/sikstack:setup`은 컴퓨터마다 한 번 실행합니다. 그다음 아무 git 저장소에서:

    /sikstack:sik-mode

`sik-mode`는 저장소가 어디까지 와 있는지 읽고 다음 단계를 제안합니다.

### Antigravity

sikstack은 Antigravity에서도 쓸 수 있습니다. 터미널에서 실행합니다. 업데이트도 같은 명령입니다:

    agy plugin install https://github.com/sikstack/sikstack/tree/main/plugins/sikstack-antigravity

### 예전 설치 옮기기

2026년 12월 23일 전에 설치했다면 업데이트가 안 될 수 있습니다. 이 저장소를 같은 이름으로 새로 만들었기 때문에 Claude
Code가 "this GitHub address may belong to somebody else now"라고 알립니다. 쓰던 버전은 그대로 동작하지만 새 릴리스를
받지 못합니다. 터미널에서 한 번 옮기고 Claude Code를 다시 시작합니다:

    claude plugin uninstall sikstack@sikstack --keep-data
    claude plugin marketplace remove sikstack
    claude plugin marketplace add sikstack/sikstack
    claude plugin install sikstack@sikstack

첫 단계는 플러그인의 데이터 폴더(설치 id, 저장된 로그인, 등록)를 남겨 둡니다. 마켓플레이스만 지우면 이 폴더도
지워집니다. 선택 항목인 이메일을 설정해 두었다면 마지막 명령에 `--config email=<주소>`를 붙입니다.

## 계정 없이 쓰기

설정은 무작위 설치 id와 플러그인 버전을, 그리고 이메일을 주면 그 이메일도 sikstack.com에 등록합니다. 그 밖에는
아무것도 컴퓨터 밖으로 나가지 않고, 작업은 컴퓨터에 남습니다. sikstack.com에 닿지 않으면 설정은 그대로 끝나고,
등록은 나중에 합니다.

연결은 선택입니다. 웹에서 작업을 보려면 저장소에서 `/sikstack:link`를 실행합니다(계정이 필요합니다).
sikstack.com 페이지가 짧은 코드와 함께 열립니다. 코드가 맞는지 확인하고, 로그인하고, Connect를 누릅니다. 저장소의
이전 작업이 올라갑니다.

## 웹에서

<https://sikstack.com>은 로그인한 사용자를 위한 곳이며, 지금은 대기자 명단을 통해 소수에게만 열려 있습니다.

- **Workspace**: 저장소의 Agenda, 그 phase, slice, 판정, 그리고 문서.
- **Library**: 에이전트가 여러분이 읽도록 써 주는, 코드에 근거한 책과 문서. 읽고, 듣고, 퀴즈로 복습합니다. 영어와
  한국어로 검색합니다. 프로젝트의 문서를 공개할 수 있습니다. 터미널에서는 `sikstack library`로 저장하고, 검색하고,
  읽습니다. 계정이 있어야 하고, 조직 소유자가 컴퓨터마다 한 번 `sikstack library login`을 실행해야 합니다. 멤버는
  소유자가 만든 키를 붙여 넣습니다.
- **Feedback**: 사용자가 남긴 말을, Capture only 키로 여러분의 제품에서 수집합니다.

## 오픈 소스

sikstack은 플러그인도 sikstack.com 뒤의 서비스도 모두 MIT 라이선스이며, 이 저장소에서 개발합니다.

- **버그를 알리거나 변경을 요청할 때:** [이슈를 엽니다](https://github.com/sikstack/sikstack/issues). 공개 이슈 없이
  알리려면 Claude Code에서 `/sikstack:feedback`을 실행하거나 <https://sikstack.com>에서 **Send feedback**을 누릅니다.
- **변경을 보낼 때:** [풀 리퀘스트를 엽니다](https://github.com/sikstack/sikstack/pulls). 준비 방법과 먼저 실행할 검사는
  [`CONTRIBUTING.md`](CONTRIBUTING.md)(영어)에 있습니다.
- **보안 문제를 알릴 때:** 이슈가 아니라 비공개로 알립니다. [`SECURITY.md`](SECURITY.md)(영어)를 보세요.

## 이 저장소에 있는 것

- `plugins/sikstack/`: 플러그인. 워크플로 엔진과 그 skill, agent, hook
  ([`CHANGELOG.md`](plugins/sikstack/CHANGELOG.md)). 플러그인의 `/sikstack:explain` skill은 코드로 문서나 책을 써서
  Library에 올립니다.
- `plugins/sikstack-antigravity/`: 같은 플러그인을 Antigravity용으로 만든 것. 워크플로가 쓰며, 손으로 고치지 않습니다.
- `server/`, `web/`, `mcp-server/`, `tools/listen-runner/`: sikstack.com 뒤의 서비스.
- `.claude-plugin/marketplace.json`: 플러그인을 싣는 마켓플레이스.

## 크레딧

sikstack은 Lauren Tan이 Claude Code와 Cursor용으로 만든 플러그인
[pstack](https://github.com/cursor/plugins/tree/main/pstack)을 제 방식으로 다시 만든 것입니다. 그 원칙을 가져왔습니다:
설치하고 바로 쓰기, 계정 없이, 한 번의 설정, 일을 알맞게 보내 주는 진입점. pstack의 코드가 아니라 아이디어를
가져왔습니다. sikstack은 pstack의 포크가 아니며, Cursor나 Lauren Tan과 제휴하거나 그들의 보증을 받지 않았습니다.
[`NOTICE`](NOTICE)를 보세요.

## 라이선스

MIT, [`LICENSE`](LICENSE)를 보세요.
