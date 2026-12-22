// The Korean landing at `/ko` (P97-x6, decision D2): `LANDING`'s words in Korean, the same type (`LandingCopy`), so
// the same page draws it. What stays English, and why:
// - product names and commands: sikstack, Workspace, Library, Feedback, Agenda, phase, slice, Claude Code, every
//   command and file name;
// - the pictures' chrome: the app itself is English (TASTE: "English chrome", Korean appears as data), so a status,
//   a count, a date or a tool's label reads as the app shows it. The pictures' data (a phase's name, a document's
//   title, what a user said) is Korean, with one English document title, as the English page has one Korean one.
// Links are the English copy's own, never retyped.

import { LANDING, type LandingCopy } from "./landing";

const { install, openSource, footer } = LANDING;

export const LANDING_KO: LandingCopy = {
  lang: "ko",
  language: { label: "English", lang: "en", href: "/" },
  meta: {
    title: "sikstack — 코딩 에이전트와 하는 프로젝트의 일을 한곳에서",
    description:
      "sikstack은 Claude Code 플러그인이자 웹 앱입니다. 코딩 에이전트가 계획하고 실행하는 일, 읽으라고 써 주는 글, 사용자가 남긴 피드백을 한곳에서 봅니다.",
    siteName: "sikstack",
  },
  wordmark: "sikstack",
  mark: "sik",
  parts: {
    workspace: "Workspace",
    library: "Library",
    feedback: "Feedback",
    install: "설치",
  },
  header: {
    nav: "랜딩",
    signIn: "로그인",
    createAccount: "계정 만들기",
    dashboard: "대시보드",
    menu: "메뉴",
    skip: "본문으로 건너뛰기",
  },
  hero: {
    title: "코딩 에이전트와 하는 프로젝트의 일을 한곳에서.",
    lede: "에이전트가 계획하고 실행하는 일, 읽으라고 써 주는 글, 그리고 그 일에 사용자가 남긴 말.",
    install: "플러그인 설치",
    createAccount: "계정 만들기",
    signIn: "로그인",
    dashboard: "대시보드 열기",
  },
  picture: {
    label:
      "sikstack에서 본 프로젝트 storefront: Workspace의 phase, Library의 문서, Feedback에 사용자가 남긴 말.",
    org: "Acme",
    project: "storefront",
    visibility: "Private",
    workspace: {
      title: "Workspace",
      meta: "12 on the agenda",
      phases: [
        {
          name: "휴대폰에서 상단 바 맞추기",
          word: "In progress",
          status: "live",
          count: "1/4",
        },
        {
          name: "문단 단위로 검색하기",
          word: "Planned",
          status: "idle",
          count: "0/3",
        },
        {
          name: "하이라이트를 Markdown으로 내보내기",
          word: "In review",
          status: "active",
          count: "5/5",
        },
      ],
    },
    library: {
      title: "Library",
      meta: "132 documents",
      docs: [
        {
          title: "피드백 수집이 중복을 거르는 방법",
          lang: "ko",
          length: "6 min",
        },
        {
          title: "Rebuilding the search index, step by step",
          lang: "en",
          length: "4 min",
        },
        { title: "storefront 핸드북", lang: "ko", length: "14 chapters" },
      ],
    },
    feedback: {
      title: "Feedback",
      meta: "23 this month",
      messages: [
        {
          rating: "3/5",
          text: "검색하면 페이지는 찾는데 찾던 문단은 못 찾아요.",
          when: "2h ago",
        },
        {
          rating: "2/5",
          text: "휴대폰에서 상단 바가 화면 밖으로 나가요.",
          when: "3d ago",
        },
        {
          rating: "4/5",
          text: "하이라이트를 Markdown으로 내보내고 싶어요.",
          when: "6d ago",
        },
      ],
    },
  },
  how: {
    title: "각 부분이 이어지는 방식",
    text: "Feedback은 Workspace의 일이 되고, 끝난 일은 Library의 문서가 됩니다.",
    label:
      "sikstack의 각 부분이 이어지는 방식. Feedback은 사용자가 남긴 말이고, 그중 하나가 Workspace의 Agenda 항목이 됩니다. 코딩 에이전트, 곧 sikstack 플러그인을 쓰는 Claude Code가 Agenda를 처리하고, Workspace는 에이전트의 작업 공간에서 동기화됩니다. 에이전트는 만든 것을 Library에 책과 문서로 남깁니다.",
    feedback: { name: "Feedback", line: "사용자가 남긴 말" },
    toWorkspace: "하나가 Agenda 항목이 됩니다",
    workspace: { name: "Workspace", line: "Agenda와 그 phase" },
    toAgent: "Agenda를 처리합니다",
    agent: {
      name: "코딩 에이전트",
      line: "sikstack 플러그인을 쓰는 Claude Code",
    },
    toLibrary: "만든 것을 씁니다",
    library: { name: "Library", line: "책과 문서" },
  },
  workspace: {
    title: "Workspace",
    text: "에이전트가 계획하고 실행하는 일: 처리할 일을 모은 Agenda, 각 항목이 되는 phase, 그 slice와 판정, 프로젝트 문서입니다. 에이전트의 작업 공간에서 동기화됩니다.",
    picture: {
      label:
        "프로젝트 storefront의 Agenda: 한 항목은 phase가 되어 진행 중이고, 하나는 열려 있고, 하나는 해결됐습니다.",
      title: "Agenda",
      meta: "12 items",
      fromFeedback: "From feedback",
      items: [
        {
          title: "휴대폰에서 상단 바가 화면 밖으로 나감",
          fromFeedback: true,
          word: "In progress",
          status: "live",
        },
        {
          title: "검색이 문단이 아니라 페이지를 찾음",
          fromFeedback: true,
          word: "Open",
          status: "idle",
        },
        {
          title: "예전 문서 사이트 정리",
          fromFeedback: false,
          word: "Solved",
          status: "done",
        },
      ],
    },
  },
  install: {
    title: "Claude Code에 sikstack 설치하기",
    noAccount:
      "계정은 필요 없습니다. 저장소를 연결하기 전까지 작업은 내 컴퓨터에만 있습니다.",
    needs: [
      "Claude Code(로그인한 상태), ",
      { code: "git" },
      ", ",
      { code: "python3" },
      " 3.8 이상이 필요합니다.",
    ],
    costs:
      "쓰고 있는 Claude 요금제로 실행되며, phase 하나에 에이전트 여럿이 일합니다. sikstack.com은 지금 대기자 명단을 통해 소수에게만 열려 있습니다.",
    repo: { label: "GitHub의 플러그인", href: install.repo.href },
    steps: [
      {
        n: "1",
        title: "마켓플레이스 추가",
        command: install.steps[0].command,
        what: "마켓플레이스 명령",
      },
      {
        n: "2",
        title: "플러그인 설치",
        command: install.steps[1].command,
        what: "플러그인 설치 명령",
        note: "“not yet set”으로 나오는 옵션은 선택 항목인 이메일입니다. 건너뛰면 됩니다.",
      },
      {
        n: "3",
        title: "설정, 컴퓨터마다 한 번",
        command: install.steps[2].command,
        what: "설정 명령",
      },
      {
        n: "4",
        title: "저장소에서 시작",
        command: install.steps[3].command,
        what: "sik-mode 명령",
      },
    ],
    link: {
      title: "선택: 웹에서 보기",
      command: install.link.command,
      what: "연결 명령",
      needs: "계정이 필요합니다.",
    },
    move: {
      title: "예전 마켓플레이스에서 옮기기",
      text: "0.25.0 전에 설치했나요? 터미널에서 한 번 옮기고 Claude Code를 다시 시작합니다. 로그인은 그대로 남습니다.",
      command: install.move.command,
      what: "옮기기 명령",
    },
  },
  library: {
    title: "Library",
    text: "에이전트가 읽으라고 써 준 책과 문서입니다. 코드에 근거합니다.",
    facts: [
      "책처럼 읽고, 듣고, 퀴즈로 복습합니다.",
      "영어와 한국어를 함께 검색합니다.",
      "프로젝트 문서를 조직의 공개 Library에 공개합니다.",
    ],
    login: [
      "Claude Code에서 저장하려면 계정이 있어야 하고, 조직 소유자가 컴퓨터마다 한 번 ",
      { code: "sikstack library login" },
      "을 실행해야 합니다. 멤버는 소유자가 만든 키를 붙여 넣습니다.",
    ],
    assistant: "구절을 물으면 어시스턴트가 문서, 저장소, 웹을 근거로 답합니다.",
    coming: "준비 중",
    picture: {
      label:
        "storefront의 문서를 리더에서 연 모습: 하이라이트 하나와 메모 하나.",
      title: "피드백 수집이 중복을 거르는 방법",
      project: "storefront",
      length: "6 min",
      date: "Nov 14",
      tools: ["A−", "A+", "Listen"],
      before: "수집은 메시지의 첫 사본을 남기고 나머지는 셉니다. 두 메시지가 ",
      mark: "같은 키에서 오고 같은 내용을 담고",
      after: ", 10분 안에 들어오면 하나로 봅니다.",
      noteLabel: "Your note",
      note: "10분이면 위젯의 재시도까지 들어갑니다.",
    },
  },
  feedback: {
    title: "Feedback",
    text: "사용자가 남긴 말을 Capture only 키로 제품에서 수집합니다. 검색하고 읽다가 하나를 Workspace로 보내면 Agenda 항목이 됩니다.",
    picture: {
      label:
        "storefront에 남은 피드백 하나: 5점 중 2점이고, Workspace로 보내져 Agenda에 올라 있습니다.",
      rated: "Rated 2/5",
      when: "3d ago",
      text: "휴대폰에서 상단 바가 화면 밖으로 나가요.",
      onAgenda: "On the agenda",
      sent: "Sent Nov 13",
    },
  },
  openSource: {
    title: "오픈 소스",
    text: "sikstack은 MIT 라이선스입니다. 코드는 GitHub에 있습니다.",
    repo: { label: "GitHub의 sikstack", href: openSource.repo.href },
    contribute: {
      title: "기여하기",
      links: [
        { label: "이슈 열기", href: openSource.contribute.links[0].href },
        {
          label: "풀 리퀘스트 열기",
          href: openSource.contribute.links[1].href,
        },
        {
          label: "CONTRIBUTING.md 읽기",
          href: openSource.contribute.links[2].href,
        },
      ],
    },
  },
  footer: {
    nav: "하단 메뉴",
    github: { label: "GitHub", href: footer.github.href },
  },
};
