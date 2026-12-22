// The policy pages (`/privacy`, `/terms`) and the site footer that the landing and those pages show: every word, in
// one module. The pages (src/sikstack/legal/) hold no copy of their own.
//
// - Each page is Korean first, then English, on one page; each version carries its own `lang`. The Korean governs
//   for Korean users; the English is the same text for everyone else.
// - sikstack speaks for itself: no company and no person is named; the one contact is info@sikstack.com.
//   Nothing is sold, so no page names a plan, a price or a payment processor.
// - The sources the Privacy Policy answers to (read 2026-12-02): 개인정보 보호법 제30조 (시행 2026. 9. 11.) and its
//   시행령 제31조 (시행 2026. 11. 10.), on law.go.kr.
// - The backups' retention is `deploy/backup.sh`'s and `compose.prod.yml`'s (the newest 7 nightly backups on the
//   server) and `deploy/backup-pull.sh`'s (the newest 30 in the off-server copy).
// - The processors are the ones the code and `deploy/` show: Cloudflare (the edge, DNS, Email Routing), Resend
//   (outgoing mail), Google's Gemini API (search embeddings of a document's text), Oracle Cloud (the server, in its
//   Chuncheon region in Korea, so not a transfer abroad).

export type LegalLang = "ko" | "en";

/** A paragraph, a list or a table. An email address or an `https://` address in the text becomes a link. */
export type LegalBlock =
  | string
  | { readonly list: readonly string[] }
  | {
      readonly table: {
        readonly head: readonly string[];
        readonly rows: readonly (readonly string[])[];
      };
    };

export interface LegalSection {
  readonly id: string;
  readonly heading: string;
  readonly blocks: readonly LegalBlock[];
}

export interface LegalVersion {
  readonly lang: LegalLang;
  readonly title: string;
  /** The effective date line under the title. */
  readonly effective: string;
  readonly intro: readonly string[];
  readonly sections: readonly LegalSection[];
}

export interface LegalDoc {
  readonly path: string;
  readonly meta: { readonly title: string; readonly description: string };
  readonly ko: LegalVersion;
  readonly en: LegalVersion;
}

const EMAIL = "info@sikstack.com";

/** The one contact, on every page and in the footer. */
export const CONTACT_EMAIL = EMAIL;

/** The two policy pages, in the footer's order. */
export const LEGAL_LINKS = [
  { href: "/terms", ko: "이용약관", en: "Terms" },
  { href: "/privacy", ko: "개인정보처리방침", en: "Privacy" },
] as const;

/** The site footer under the landing and the policy pages: the two pages, then the one contact. */
export const SITE_FOOTER = {
  label: "sikstack",
  nav: "약관과 정책 · Policies",
  contact: { ko: "문의", en: "Contact" },
} as const;

/** The pages' own top bar: the wordmark home and the language jump. */
export const LEGAL_FRAME = {
  wordmark: "sikstack",
  home: "sikstack home",
  skip: "Skip to content",
  jump: { label: "Language", ko: "한국어", en: "English" },
} as const;

// ── Privacy (개인정보처리방침) ────────────────────────────────────────────────────────────────────────────────

const PROCESSORS_KO = {
  head: ["수탁자", "위탁 업무", "서버 위치"],
  rows: [
    [
      "Cloudflare, Inc.",
      "웹사이트 접속 중계와 보안, 도메인(DNS), info@sikstack.com으로 오는 메일의 전달",
      "미국 및 Cloudflare의 전 세계 네트워크",
    ],
    [
      "Resend",
      "서비스 메일 발송(가입 확인, 비밀번호 재설정, 초대, 알림)",
      "미국",
    ],
    [
      "Google LLC (Gemini API)",
      "문서 검색을 위한 임베딩 생성(게시한 문서의 제목과 본문을 보냄)",
      "미국",
    ],
    [
      "Oracle Corporation (Oracle Cloud)",
      "서버 운영과 데이터·백업 보관",
      "대한민국 (Oracle Cloud 춘천 리전)",
    ],
  ],
} as const;

const PROCESSORS_EN = {
  head: ["Processor", "What it does for us", "Where"],
  rows: [
    [
      "Cloudflare, Inc.",
      "Carries and protects traffic to the site, runs our DNS, and forwards mail sent to info@sikstack.com",
      "United States and Cloudflare's global network",
    ],
    [
      "Resend",
      "Sends the service's mail (sign-up checks, password resets, invites, alerts)",
      "United States",
    ],
    [
      "Google LLC (Gemini API)",
      "Makes search embeddings of documents (receives a published document's title and text)",
      "United States",
    ],
    [
      "Oracle Corporation (Oracle Cloud)",
      "Runs our server and stores the data and its backups",
      "Republic of Korea (Oracle Cloud Chuncheon region)",
    ],
  ],
} as const;

export const PRIVACY: LegalDoc = {
  path: "/privacy",
  meta: {
    title: "개인정보처리방침 · Privacy Policy",
    description:
      "How sikstack collects, uses, keeps and deletes personal information, in Korean and English.",
  },
  ko: {
    lang: "ko",
    title: "개인정보처리방침",
    effective: "시행일: 2026년 12월 2일",
    intro: [
      "sikstack(https://sikstack.com, 이하 “서비스”)은 「개인정보 보호법」 제30조에 따라 이용자의 개인정보를 어떻게 처리하는지 다음과 같이 알립니다.",
    ],
    sections: [
      {
        id: "ko-purpose",
        heading: "1. 개인정보의 처리 목적",
        blocks: [
          "sikstack은 다음 목적으로만 개인정보를 처리하며, 목적이 바뀌면 미리 알리고 필요한 동의를 받습니다.",
          {
            list: [
              "회원 가입과 로그인, 계정 관리, 본인 확인(가입 확인 메일, 비밀번호 재설정)",
              "서비스 제공: 조직과 프로젝트, Library 문서와 책, Feedback, Workspace 기록, 디자인 빌드의 저장과 공유",
              "서비스 알림과 문의 답변: 초대, Feedback 알림, 고객 문의 응대",
              "부정 이용 방지와 보안: 요청 횟수 제한, 이용 정지, 장애 대응",
            ],
          },
        ],
      },
      {
        id: "ko-items",
        heading: "2. 처리하는 개인정보의 항목",
        blocks: [
          {
            table: {
              head: ["구분", "항목"],
              rows: [
                [
                  "계정",
                  "이메일 주소, 비밀번호(암호화된 해시로만 저장), 이메일 주소 인증 기록, 로그인 세션",
                ],
                [
                  "서비스 이용 중 만드는 정보",
                  "조직·프로젝트 이름, 올린 문서·책·디자인 빌드, 읽기 기록(하이라이트, 메모, 읽은 위치), 초대한 사람의 이메일 주소",
                ],
                [
                  "Feedback과 Workspace",
                  "남긴 메시지·평가·첨부 파일, 처리 기록, 작업 기록과 처리 기록의 작성자 표시(이메일 주소나 그 @ 앞부분), 플러그인 설치와 연결한 저장소 이름",
                ],
                ["대기자 명단", "신청한 이메일 주소"],
                [
                  "자동으로 생성되는 정보",
                  "접속 IP 주소, 접속 시각, 요청한 주소, 브라우저 정보(서버 접속 기록), 쿠키",
                ],
              ],
            },
          },
          "sikstack은 주민등록번호와 「개인정보 보호법」 제23조의 민감정보를 수집하지 않습니다.",
        ],
      },
      {
        id: "ko-retention",
        heading: "3. 개인정보의 처리 및 보유 기간",
        blocks: [
          {
            list: [
              "계정과 서비스 이용 중 만든 정보: 계정을 삭제할 때까지",
              "대기자 명단의 이메일 주소: 가입 안내를 마치거나 삭제를 요청할 때까지",
              "서버 접속 기록: 보안과 장애 대응의 목적을 이룰 때까지",
              "백업: 매일 만들어 서버에 7일, sikstack이 관리하는 별도 사본에 30일까지 보관하고, 그보다 오래된 백업은 차례로 삭제",
              "법령이 보관을 요구하는 거래 기록: 그 법령이 정한 기간 동안",
            ],
          },
        ],
      },
      {
        id: "ko-destroy",
        heading: "4. 개인정보의 파기 절차와 방법",
        blocks: [
          "보유 기간이 끝나거나 계정을 삭제하면 지체 없이 데이터베이스의 기록과 저장된 파일을 삭제합니다. 백업에 남은 사본은 백업이 교체되며 함께 사라집니다(서버는 7일, 별도 사본은 30일 안에). 법령에 따라 보관해야 하는 기록은 다른 정보와 분리해 그 기간 동안만 보관한 뒤 삭제합니다. 전자 파일은 복구할 수 없는 방법으로 삭제하며, 종이 문서는 만들지 않습니다.",
        ],
      },
      {
        id: "ko-delete-account",
        heading: "5. 계정 삭제와 삭제 후에도 남는 정보",
        blocks: [
          "로그인한 상태에서 계정 페이지(/account)의 “Delete account”(계정 삭제)를 누르고, 이메일 주소를 다시 입력한 뒤 비밀번호를 입력하면 계정이 영구히 삭제되고 로그아웃됩니다. 로그인할 수 없다면 info@sikstack.com으로 요청해 주세요. 본인 확인 후 sikstack이 삭제합니다.",
          {
            list: [
              "함께 삭제되는 것: 계정(이메일 주소, 비밀번호 해시), 로그인 세션, 이메일 인증 코드와 비밀번호 재설정 코드, 읽기·리뷰·Listen 진행 기록, 혼자 속한 모든 조직과 그 조직의 프로젝트·문서·책·디자인 빌드·Feedback·연결한 Workspace·API 키·파일",
              "그 밖에: 다른 조직의 멤버십이 끝나고, 이 이메일 주소로 보낸 조직 초대가 삭제되며, 설치하거나 연결한 sikstack 설치 기록에서 이메일 주소가 지워집니다.",
              "다른 멤버가 있는 조직의 유일한 소유자라면 삭제가 거절됩니다. 먼저 다른 멤버를 소유자로 만들거나 멤버를 내보내 주세요.",
            ],
          },
          "삭제 후에도 남는 정보: 다른 사람과 함께 쓰는 조직에 더한 것(문서, Feedback, 댓글, Workspace 기록, 그리고 Feedback 상태를 정한 사람 표시 “person:<이메일 주소>”와 Workspace 기록 작성자 표시 “person:<이메일 주소의 @ 앞부분>”), 서버 접속 기록(3항의 기간까지), 백업(교체될 때까지, 최대 30일), 법령이 보관을 요구하는 거래 기록. Workspace 기록은 멤버들의 자체 저장소에도 복사되어 sikstack이 지울 수 없습니다.",
        ],
      },
      {
        id: "ko-third-party",
        heading: "6. 개인정보의 제3자 제공",
        blocks: [
          "sikstack은 이용자의 개인정보를 제3자에게 제공하지 않습니다. 법률에 특별한 규정이 있거나 수사기관이 법령에 정한 절차에 따라 요구하는 경우에만 예외로 합니다.",
        ],
      },
      {
        id: "ko-processors",
        heading: "7. 개인정보 처리의 위탁",
        blocks: [
          "sikstack은 서비스 제공을 위해 다음과 같이 개인정보 처리 업무를 위탁합니다. 위탁 계약에서 목적 밖의 처리 금지, 안전성 확보 조치, 재위탁 제한 등을 정하고 있습니다.",
          { table: PROCESSORS_KO },
        ],
      },
      {
        id: "ko-transfer",
        heading: "8. 개인정보의 국외 이전",
        blocks: [
          "서비스 제공 계약의 이행을 위해 처리 위탁·보관이 필요하므로, 「개인정보 보호법」 제28조의8 제1항 제3호에 따라 이 처리방침에 공개하고 다음과 같이 개인정보를 국외로 이전합니다.",
          {
            table: {
              head: [
                "이전받는 자(연락처)",
                "국가",
                "이전 항목",
                "시기와 방법",
                "이용 목적과 보유 기간",
              ],
              rows: [
                [
                  "Cloudflare, Inc. (https://www.cloudflare.com/privacypolicy/)",
                  "미국",
                  "접속 IP 주소와 요청 정보, 서비스와 주고받는 모든 데이터",
                  "서비스를 이용할 때마다 네트워크로 전송",
                  "접속 중계와 보안. 위탁 계약이 끝날 때까지",
                ],
                [
                  "Resend (https://resend.com/legal/privacy-policy)",
                  "미국",
                  "받는 사람의 이메일 주소, 메일 내용",
                  "메일을 보낼 때 네트워크로 전송",
                  "메일 발송. 위탁 계약이 끝날 때까지",
                ],
                [
                  "Google LLC (https://policies.google.com/privacy)",
                  "미국",
                  "게시한 문서의 제목과 본문",
                  "문서를 게시하거나 고칠 때 네트워크로 전송",
                  "검색용 임베딩 생성. 위탁 계약이 끝날 때까지",
                ],
              ],
            },
          },
          "국외 이전을 원하지 않으면 서비스 이용을 멈추고 계정을 삭제할 수 있습니다. 이 경우 서비스를 이용할 수 없습니다.",
        ],
      },
      {
        id: "ko-rights",
        heading: "9. 정보주체의 권리·의무와 행사 방법",
        blocks: [
          "이용자는 언제든지 자기 개인정보의 열람, 정정, 삭제, 처리정지를 요구하고 동의를 철회할 수 있습니다. 이메일 주소와 비밀번호는 서비스 안에서 바꿀 수 있고, 계정은 5항의 방법으로 직접 삭제할 수 있습니다. 그 밖의 요구는 info@sikstack.com으로 보내 주시면 지체 없이 조치하고 결과를 알려 드립니다. 대리인을 통해서도 요구할 수 있습니다.",
          "서비스는 만 14세 미만 아동의 가입을 받지 않습니다. 이용자는 자신의 개인정보를 정확하게 유지하고, 다른 사람의 개인정보를 그 사람의 동의 없이 서비스에 올리지 않아야 합니다.",
        ],
      },
      {
        id: "ko-security",
        heading: "10. 개인정보의 안전성 확보 조치",
        blocks: [
          {
            list: [
              "비밀번호는 argon2id 해시로만 저장하며, 로그인 세션과 API 키, 초대·이메일 인증·재설정 코드도 해시로 저장합니다.",
              "서비스와의 모든 통신은 HTTPS로 암호화합니다.",
              "서버와 데이터베이스에 접근할 수 있는 사람은 개인정보 보호책임자 한 명뿐이며, 접근은 키 인증으로만 합니다.",
              "요청 횟수 제한과 이용 정지로 부정 이용을 막고, 백업을 매일 만듭니다.",
            ],
          },
        ],
      },
      {
        id: "ko-cookies",
        heading: "11. 자동 수집 장치(쿠키)의 설치·운영과 거부",
        blocks: [
          "서비스는 로그인 유지, 선택한 조직 기억, 시간대 표시, 한 번만 보이는 안내에 필요한 쿠키만 씁니다. 광고나 방문 분석을 위한 쿠키와 추적 도구는 쓰지 않습니다. 브라우저 설정에서 쿠키를 거부할 수 있으나, 그 경우 로그인이 필요한 기능을 쓸 수 없습니다.",
        ],
      },
      {
        id: "ko-officer",
        heading: "12. 개인정보 보호책임자",
        blocks: [
          "개인정보 처리에 관한 문의, 불만, 피해 구제는 개인정보 보호책임자에게 연락해 주세요.",
          { list: ["개인정보 보호책임자 연락처: info@sikstack.com"] },
          "개인정보 침해에 대한 상담이나 분쟁 조정이 필요하면 개인정보보호위원회의 개인정보 분쟁조정위원회(1833-6972)에 문의할 수 있습니다.",
        ],
      },
      {
        id: "ko-other",
        heading: "13. 그 밖의 사항",
        blocks: [
          "가명정보: sikstack은 가명정보를 처리하지 않습니다. 국외에서의 직접 수집: sikstack은 대한민국에서 서비스를 운영하며 해당하지 않습니다.",
          "이 처리방침을 바꾸면 시행 7일 전부터 이 페이지에 알리며, 이용자에게 불리한 변경은 30일 전부터 알립니다. 이 처리방침과 이용자와의 계약 내용이 다르면 이용자에게 유리한 쪽을 적용합니다.",
        ],
      },
    ],
  },
  en: {
    lang: "en",
    title: "Privacy Policy",
    effective: "Effective December 2, 2026",
    intro: [
      "sikstack (https://sikstack.com, the “Service”, “we”) is the controller of the personal information it processes. This policy says how we handle it, as Article 30 of Korea's Personal Information Protection Act requires. The Korean version above governs for users in Korea.",
    ],
    sections: [
      {
        id: "en-purpose",
        heading: "1. Why we process personal information",
        blocks: [
          "We process personal information only for these purposes; if a purpose changes we tell you first and ask for any consent the law needs.",
          {
            list: [
              "Sign-up, sign-in and running your account, including the sign-up check mail and password resets",
              "Providing the Service: storing and sharing your orgs and projects, Library documents and books, Feedback, Workspace records and design builds",
              "Service mail and support: invites, Feedback alerts and answers to your questions",
              "Security and abuse prevention: rate limits, suspensions and fixing outages",
            ],
          },
        ],
      },
      {
        id: "en-items",
        heading: "2. What we collect",
        blocks: [
          {
            table: {
              head: ["Kind", "Items"],
              rows: [
                [
                  "Account",
                  "Email address, password (stored only as a one-way hash), the record of verifying your address, sign-in sessions",
                ],
                [
                  "What you create",
                  "Org and project names, documents, books and design builds you upload, reading records (highlights, notes, where you stopped), the email addresses of people you invite",
                ],
                [
                  "Feedback and Workspace",
                  "Messages, ratings and attachments, triage records, who wrote a Workspace record or set a Feedback state (your email address, or its part before @), plugin installs and the names of linked repositories",
                ],
                ["Waitlist", "The email address you gave"],
                [
                  "Generated automatically",
                  "IP address, time, requested address and browser details (server logs), cookies",
                ],
              ],
            },
          },
          "We never collect resident registration numbers or the sensitive information Article 23 of the Act describes.",
        ],
      },
      {
        id: "en-retention",
        heading: "3. How long we keep it",
        blocks: [
          {
            list: [
              "Your account and what you create: until you delete your account",
              "A waitlist email address: until we have sent the sign-up notice, or you ask us to delete it",
              "Server logs: until their security and troubleshooting purpose is met",
              "Backups: made daily, kept 7 days on the server and up to 30 days in a separate copy we hold, then deleted in turn",
              "Transaction records a law requires us to keep: for the period that law sets",
            ],
          },
        ],
      },
      {
        id: "en-destroy",
        heading: "4. How we delete it",
        blocks: [
          "When a retention period ends or you delete your account, we delete the database records and stored files without delay. Copies in backups disappear as the backups are replaced: within 7 days on the server, and within 30 days in the separate copy. Records a law requires us to keep are held apart from other data for that period only, then deleted. Electronic files are deleted so they cannot be restored; we keep no paper records.",
        ],
      },
      {
        id: "en-delete-account",
        heading: "5. Deleting your account, and what stays",
        blocks: [
          "Signed in, open your account page (/account), choose “Delete account”, type your email address again and enter your password: the account is deleted for good and you are signed out. If you cannot sign in, write to info@sikstack.com; we confirm it is you and delete it.",
          {
            list: [
              "Deleted with it: the account (email address, password hash), its sessions, email verification codes and password-reset codes, its reading, review and Listen progress, and every org you alone are in, with its projects, documents, books, design builds, Feedback, linked Workspace, API keys and files",
              "Also: your memberships of other orgs end, the org invites sent to your address are deleted, and your address is cleared from the sikstack installs you set up or connected.",
              "If you are the only owner of an org that has other members, the deletion is refused: make one of them an owner, or remove them, first.",
            ],
          },
          "What stays after a deletion: what you added to an org you share with others (its documents, Feedback, comments and Workspace notes, and the marks naming who set a Feedback state, “person:<your email>”, or wrote a Workspace note, “person:<the part before @>”), server logs (for the period in section 3), backups until they roll off (up to 30 days), and transaction records a law requires us to keep. Workspace notes are also copied into members' own checkouts, beyond our reach.",
        ],
      },
      {
        id: "en-third-party",
        heading: "6. Sharing with third parties",
        blocks: [
          "We do not give your personal information to third parties, except where a law specifically requires it or an investigating authority asks through the procedure a law sets.",
        ],
      },
      {
        id: "en-processors",
        heading: "7. Processors who handle it for us",
        blocks: [
          "These processors handle personal information on our behalf, under contracts that limit them to that work, require security measures and restrict sub-processing.",
          { table: PROCESSORS_EN },
        ],
      },
      {
        id: "en-transfer",
        heading: "8. Transfers outside Korea",
        blocks: [
          "Running the Service needs these processors, so under Article 28-8(1)(3) of the Act we disclose the transfers here.",
          {
            table: {
              head: [
                "Recipient (contact)",
                "Country",
                "Items",
                "When and how",
                "Purpose and retention",
              ],
              rows: [
                [
                  "Cloudflare, Inc. (https://www.cloudflare.com/privacypolicy/)",
                  "United States",
                  "IP address and request details, all data sent to and from the Service",
                  "Over the network, each time you use the Service",
                  "Carrying and protecting traffic; until the contract ends",
                ],
                [
                  "Resend (https://resend.com/legal/privacy-policy)",
                  "United States",
                  "The recipient's email address and the mail's content",
                  "Over the network, when a mail is sent",
                  "Sending mail; until the contract ends",
                ],
                [
                  "Google LLC (https://policies.google.com/privacy)",
                  "United States",
                  "A published document's title and text",
                  "Over the network, when a document is published or edited",
                  "Making search embeddings; until the contract ends",
                ],
              ],
            },
          },
          "If you do not want these transfers, stop using the Service and delete your account; the Service cannot run without them.",
        ],
      },
      {
        id: "en-rights",
        heading: "9. Your rights and how to use them",
        blocks: [
          "You can ask at any time to see, correct, delete or stop the processing of your personal information, and withdraw consent. You can change your email address and password in the Service and delete your account yourself (section 5). For anything else, write to info@sikstack.com; we act without delay and tell you the result. Someone you authorise may ask for you.",
          "The Service is not for children under 14, and we do not accept their sign-ups. Keep your own information accurate, and do not upload anyone else's personal information without their consent.",
        ],
      },
      {
        id: "en-security",
        heading: "10. How we keep it safe",
        blocks: [
          {
            list: [
              "Passwords are stored only as argon2id hashes; sessions, API keys and invite, email verification and reset codes are stored as hashes too.",
              "All traffic to and from the Service is encrypted with HTTPS.",
              "Only the privacy officer can reach the server and the database, and only with key authentication.",
              "Rate limits and suspensions stop abuse, and backups are made daily.",
            ],
          },
        ],
      },
      {
        id: "en-cookies",
        heading: "11. Cookies",
        blocks: [
          "We use only the cookies the Service needs: to keep you signed in, remember the org you chose, show times in your time zone and show a one-time notice. We use no advertising or analytics cookies and no tracking tools. You can refuse cookies in your browser, but then you cannot use the features that need you signed in.",
        ],
      },
      {
        id: "en-officer",
        heading: "12. Privacy officer",
        blocks: [
          "Send questions, complaints and requests about personal information to our privacy officer.",
          { list: ["Privacy officer's contact: info@sikstack.com"] },
          "For advice or mediation about an infringement, you can also contact the Personal Information Dispute Mediation Committee of Korea's Personal Information Protection Commission (+82 1833-6972).",
        ],
      },
      {
        id: "en-other",
        heading: "13. Other matters",
        blocks: [
          "We do not process pseudonymised information. We run the Service from Korea, so we do not collect Korean users' information directly from abroad.",
          "We post any change to this policy on this page 7 days before it takes effect, or 30 days before for a change against your interests. Where this policy and your contract with us differ, the one more favourable to you applies.",
        ],
      },
    ],
  },
};

// ── Terms (이용약관) ─────────────────────────────────────────────────────────────────────────────────────────

export const TERMS: LegalDoc = {
  path: "/terms",
  meta: {
    title: "이용약관 · Terms of Service",
    description: "The terms between sikstack and its users, in Korean and English.",
  },
  ko: {
    lang: "ko",
    title: "이용약관",
    effective: "시행일: 2026년 12월 2일",
    intro: [
      "이 약관은 sikstack(https://sikstack.com, 이하 “서비스”)의 이용 조건을 정합니다. 서비스를 계속 이용하면 이 약관에 동의한 것으로 봅니다.",
    ],
    sections: [
      {
        id: "ko-provider",
        heading: "1. 서비스 운영",
        blocks: ["서비스는 sikstack이 운영합니다. 문의: info@sikstack.com"],
      },
      {
        id: "ko-service",
        heading: "2. 서비스",
        blocks: [
          "sikstack은 Claude Code 플러그인과 웹 앱입니다. 코딩 에이전트가 계획하고 실행한 일(Workspace), 이용자가 읽을 수 있도록 쓴 문서와 책(Library), 이용자의 사용자가 남긴 의견(Feedback)을 한곳에 모읍니다. 플러그인은 MIT 라이선스의 오픈 소스이며, 웹 앱은 sikstack이 운영합니다.",
        ],
      },
      {
        id: "ko-account",
        heading: "3. 계정",
        blocks: [
          "만 14세 이상만 가입할 수 있습니다. 정확한 이메일 주소로 가입하고, 비밀번호와 API 키를 안전하게 관리해야 합니다. 계정에서 일어난 활동은 이용자의 책임입니다. 계정은 언제든지 직접 삭제할 수 있습니다(개인정보처리방침 5항).",
        ],
      },
      {
        id: "ko-charges",
        heading: "4. 이용 요금",
        blocks: [
          "서비스 이용에는 요금이 없습니다. 지금은 대기자 명단을 통해 소수의 이용자에게만 열려 있습니다.",
        ],
      },
      {
        id: "ko-acceptable-use",
        heading: "5. 허용되지 않는 이용",
        blocks: [
          "다음 행위를 금지합니다.",
          {
            list: [
              "법령에 어긋나는 이용, 사기, 스팸",
              "다른 사람의 지식재산권이나 개인정보를 침해하는 콘텐츠의 게시",
              "악성 코드 배포, 피싱 페이지나 사칭 페이지의 게시",
              "서비스의 보안을 해치는 행위: 취약점 탐색, 무단 접근, 무단 스크래핑, 과도한 요청",
              "요청 횟수 제한 같은 서비스의 제한을 피하려고 계정을 여러 개 만들거나 우회하는 행위",
            ],
          },
        ],
      },
      {
        id: "ko-content",
        heading: "6. 콘텐츠와 삭제 권한",
        blocks: [
          "이용자가 올린 콘텐츠의 권리는 이용자에게 있습니다. 이용자는 sikstack이 서비스를 운영하는 데 필요한 범위에서(저장, 처리, 이용자가 정한 공유 범위에 따른 표시) 그 콘텐츠를 이용하도록 허락합니다. 공유 범위(Members, 링크가 있는 사람, Public)는 이용자가 정합니다.",
          "sikstack은 이 약관이나 법령을 어긴 콘텐츠를 알리지 않고 삭제하거나 비공개로 할 수 있고, 그 계정을 정지할 수 있습니다. 권리 침해 신고는 info@sikstack.com으로 보내 주세요. 확인 후 조치합니다.",
        ],
      },
      {
        id: "ko-ip",
        heading: "7. 지식재산권",
        blocks: [
          "서비스와 그 소프트웨어, 상표에 대한 권리는 sikstack에 있습니다. 플러그인과 공개된 소스 코드는 각 저장소의 라이선스(MIT)를 따릅니다.",
        ],
      },
      {
        id: "ko-warranty",
        heading: "8. 보증과 책임의 한계",
        blocks: [
          "sikstack은 서비스가 중단 없이 또는 오류 없이 제공된다고 보증하지 않습니다. sikstack은 고의나 중대한 과실이 없는 한, 법령이 허용하는 범위에서 서비스 이용으로 생긴 간접 손해에 책임지지 않습니다.",
        ],
      },
      {
        id: "ko-suspension",
        heading: "9. 이용 정지와 해지",
        blocks: [
          "sikstack은 이 약관을 중대하게 또는 반복해서 어기는 경우, 보안이나 사기 위험이 있는 경우 계정을 정지하거나 계약을 해지할 수 있습니다. 이용자는 언제든지 계정을 삭제해 계약을 끝낼 수 있습니다.",
        ],
      },
      {
        id: "ko-changes",
        heading: "10. 약관의 변경",
        blocks: [
          "약관을 바꾸면 시행 7일 전부터 이 페이지에 알리며, 이용자에게 불리한 변경은 30일 전부터 알립니다. 변경에 동의하지 않으면 계정을 삭제할 수 있습니다.",
        ],
      },
      {
        id: "ko-law",
        heading: "11. 준거법과 관할",
        blocks: [
          "이 약관은 대한민국 법을 따르며, 분쟁은 「민사소송법」에 따른 관할 법원에서 해결합니다. 문의: info@sikstack.com",
        ],
      },
    ],
  },
  en: {
    lang: "en",
    title: "Terms of Service",
    effective: "Effective December 2, 2026",
    intro: [
      "These terms govern your use of sikstack (https://sikstack.com, the “Service”, “we”). By continuing to use the Service you accept these terms. The Korean version above governs for users in Korea.",
    ],
    sections: [
      {
        id: "en-provider",
        heading: "1. Who runs the Service",
        blocks: ["sikstack runs the Service. Contact: info@sikstack.com"],
      },
      {
        id: "en-service",
        heading: "2. The Service",
        blocks: [
          "sikstack is a Claude Code plugin and web app. It keeps in one place what your coding agents plan and run (Workspace), what they write for you to read (Library) and what your users said (Feedback). The plugin is open source under the MIT licence; we run the web app.",
        ],
      },
      {
        id: "en-account",
        heading: "3. Your account",
        blocks: [
          "You must be 14 or older. Sign up with an accurate email address and keep your password and API keys safe; you are responsible for what happens in your account. You can delete your account at any time (Privacy Policy, section 5).",
        ],
      },
      {
        id: "en-charges",
        heading: "4. Charges",
        blocks: [
          "The Service costs nothing to use. For now it is open to a few people, through the waitlist.",
        ],
      },
      {
        id: "en-acceptable-use",
        heading: "5. Acceptable use",
        blocks: [
          "You may not:",
          {
            list: [
              "use the Service unlawfully, for fraud or for spam;",
              "post content that infringes anyone's intellectual property or privacy;",
              "spread malware, or host phishing or impersonation pages;",
              "harm the Service's security: probing for weaknesses, unauthorised access, unauthorised scraping or excessive requests;",
              "open several accounts, or work around the Service, to get past its limits, such as its rate limits.",
            ],
          },
        ],
      },
      {
        id: "en-content",
        heading: "6. Your content and our right to remove it",
        blocks: [
          "You own the content you upload. You let us store, process and show it as far as running the Service needs, within the sharing you choose (Members, anyone with the link, or Public).",
          "We may remove content, or make it private, without notice when it breaks these terms or the law, and we may suspend the account that posted it. Send infringement notices to info@sikstack.com; we review each one and act on it.",
        ],
      },
      {
        id: "en-ip",
        heading: "7. Our intellectual property",
        blocks: [
          "We own the Service, its software and its marks. The plugin and our published source code are under their repositories' licence (MIT).",
        ],
      },
      {
        id: "en-warranty",
        heading: "8. Warranty and liability",
        blocks: [
          "We do not guarantee that the Service will be uninterrupted or error-free. Except for our wilful misconduct or gross negligence, and as far as the law allows, we are not liable for indirect losses from using the Service.",
        ],
      },
      {
        id: "en-suspension",
        heading: "9. Suspension and termination",
        blocks: [
          "We may suspend your account or end this agreement for a material or repeated breach of these terms, or a security or fraud risk. You may end it at any time by deleting your account.",
        ],
      },
      {
        id: "en-changes",
        heading: "10. Changes to these terms",
        blocks: [
          "We post any change on this page 7 days before it takes effect, or 30 days before for a change against your interests. If you do not accept a change, you can delete your account.",
        ],
      },
      {
        id: "en-law",
        heading: "11. Governing law",
        blocks: [
          "These terms are governed by the laws of the Republic of Korea; disputes go to the court that has jurisdiction under Korea's Civil Procedure Act. Contact: info@sikstack.com",
        ],
      },
    ],
  },
};
