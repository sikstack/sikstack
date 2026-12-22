---
title: "HTTP 캐시는 어떻게 동작하는가"
format: native
syntax: 1
lang: ko
summary: 브라우저와 CDN이 응답을 언제 다시 쓰고 언제 서버에 다시 묻는지, Cache-Control과 검증 요청을 중심으로 설명합니다.
---
## 왜 캐시를 배우는가 {#why}

웹 페이지 하나를 여는 데 필요한 요청은 보통 수십 개에서 수백 개입니다. 그 가운데 대부분은 어제도 받았고 내일도 똑같이 받을 파일입니다. 로고 이미지, 글꼴, 번들된 자바스크립트가 그렇습니다. **HTTP 캐시**는 이런 응답의 사본을 요청하는 쪽 가까이에 두었다가, 같은 요청이 다시 오면 서버까지 가지 않고 그 사본으로 답하는 장치입니다. 잘 설정하면 두 번째 방문이 눈에 띄게 빨라지고 서버가 처리할 요청도 줄어듭니다.

문제는 사본을 언제까지 믿어도 되는가입니다. 너무 오래 믿으면 사용자는 고친 버그를 계속 보게 되고, 너무 짧게 믿으면 캐시를 둔 의미가 없습니다. 이 문서는 캐시가 그 판단을 내리는 규칙을 순서대로 따라갑니다. 규칙의 원문은 [RFC 9111](https://www.rfc-editor.org/rfc/rfc9111)이고, 여기서는 실무에서 매일 만나는 부분만 다룹니다.

> 컴퓨터 과학에서 어려운 일은 딱 두 가지다. 캐시 무효화와 이름 짓기.
>
> Phil Karlton

> [!NOTE] 이 문서가 다루는 캐시
> 브라우저 안의 캐시와, 브라우저와 서버 사이에 있는 CDN 같은 공유 캐시입니다. 서버 안쪽의 Redis나 데이터베이스 캐시는 다른 규칙을 따르므로 다루지 않습니다.

## 응답 하나의 일생 {#lifecycle}

캐시에 저장된 응답은 두 가지 상태 가운데 하나입니다. **신선한**(fresh) 응답은 서버에 묻지 않고 바로 다시 쓸 수 있습니다. **낡은**(stale) 응답은 쓰기 전에 서버에 아직 유효한지 물어야 합니다. 캐시 설정이란 결국 "얼마 동안 신선한가"와 "낡은 뒤에는 어떻게 확인하는가" 두 질문에 답하는 일입니다.

```diagram #entry-states
kind: state
title: 캐시에 저장된 응답의 두 상태
caption: 검증에 성공하면 낡은 사본이 다시 신선해집니다.
initial: fresh
nodes:
  - {id: fresh, label: 신선함, tone: ok}
  - {id: stale, label: 낡음, tone: warn}
edges:
  - {from: fresh, to: stale, label: max-age가 지남}
  - {from: stale, to: fresh, label: 304로 검증됨}
```

### 신선함: 다시 묻지 않고 쓰는 시간 {#freshness}

서버는 응답의 `Cache-Control` 헤더로 신선한 기간을 알립니다. `Cache-Control: max-age=3600`은 "이 응답은 만들어진 뒤 3600초 동안 신선하다"는 뜻입니다. 그동안 브라우저는 네트워크 요청을 아예 보내지 않습니다. 개발자 도구의 네트워크 탭에 `(disk cache)`나 `(memory cache)`로 표시되는 요청이 이 경우입니다.

#### max-age는 어디서부터 세는가 {#max-age}

`max-age`는 브라우저가 응답을 받은 시각이 아니라 **원본 서버가 응답을 만든 시각**부터 셉니다. 응답이 CDN에 40초 머물다 왔다면 CDN은 `Age: 40` 헤더를 붙이고, 브라우저는 `max-age`에서 40초를 뺀 만큼만 신선하다고 봅니다. 그래서 `max-age=60`인 응답이 브라우저에서는 20초 만에 낡을 수 있습니다.

#### 헤더가 없으면 캐시하지 않는가 {#heuristic}

그렇지 않습니다. `Cache-Control`도 `Expires`도 없는 응답에 `Last-Modified`가 있으면, 캐시는 **휴리스틱**으로 신선한 기간을 정해도 됩니다. 흔한 방식은 마지막 수정 뒤 지난 시간의 10%입니다. 열흘 전에 고친 파일이라면 하루 동안 다시 묻지 않을 수 있다는 뜻입니다. 의도하지 않은 캐시는 대부분 여기서 나옵니다.

> [!WARNING] 헤더를 비워 두는 것은 "캐시하지 마라"가 아닙니다
> 캐시되면 안 되는 응답에는 `Cache-Control: no-store`를 명시해야 합니다. 아무것도 쓰지 않으면 브라우저가 알아서 정합니다.

### 검증: 바뀌었는지만 묻기 {#validation}

낡은 응답을 버리고 처음부터 다시 받을 필요는 없습니다. 캐시는 가지고 있는 사본의 **검증자**를 서버에 보내 "이것이 아직 맞는가"만 묻습니다. 검증자는 두 가지입니다.

- `ETag`: 서버가 응답 내용에 붙인 식별자입니다. 캐시는 다음 요청에 `If-None-Match: "v7"`처럼 실어 보냅니다.
- `Last-Modified`: 마지막 수정 시각입니다. 캐시는 `If-Modified-Since`로 보냅니다. 초 단위라서 `ETag`보다 덜 정확합니다.

내용이 그대로면 서버는 본문 없이 `304 Not Modified`만 답합니다. 캐시는 사본을 다시 신선한 상태로 돌리고 그대로 씁니다. 요청은 한 번 오갔지만 본문을 다시 내려받지 않았으므로 큰 파일일수록 이득이 큽니다.

```diagram #revalidation
kind: sequence
title: 처음 요청과 60초 뒤의 검증 요청
caption: 두 번째 요청에서 원본 서버는 본문을 보내지 않습니다.
actors:
  - {id: browser, label: 브라우저}
  - {id: cdn, label: CDN}
  - {id: origin, label: 원본 서버}
steps:
  - {from: browser, to: cdn, label: GET /app.css}
  - {from: cdn, to: origin, label: GET /app.css, note: CDN에 사본이 없음}
  - from: origin
    to: cdn
    label: '200 OK · ETag "v7" · max-age=60'
    style: dashed
  - {from: cdn, to: browser, label: 200 OK, style: dashed}
  - from: browser
    to: cdn
    label: 'GET · If-None-Match "v7"'
    note: 60초가 지나 사본이 낡음
  - from: cdn
    to: origin
    label: 'GET · If-None-Match "v7"'
  - {from: origin, to: cdn, label: 304 Not Modified, style: dashed}
  - {from: cdn, to: browser, label: 304 Not Modified, style: dashed}
```

## Cache-Control 지시어 {#directives}

`Cache-Control`에는 쉼표로 구분한 지시어를 여러 개 쓸 수 있습니다. 이름이 직관적이지 않은 것이 많아서, 표로 정리해 두고 필요할 때 찾아보는 편이 좋습니다.

| 지시어 | 누가 따르는가 | 뜻 | 자주 쓰는 곳 | 흔한 오해 |
|:--|:--|:--|:--|:--|
| `max-age=N` | 모든 캐시 | 만들어진 뒤 N초 동안 신선합니다 | 거의 모든 정적 파일 | 브라우저가 받은 시각부터 센다고 생각합니다 |
| `s-maxage=N` | 공유 캐시 | CDN에서만 `max-age` 대신 이 값을 씁니다 | HTML을 CDN에 짧게 두고 싶을 때 | 브라우저에도 적용된다고 생각합니다 |
| `no-cache` | 모든 캐시 | 저장은 하되 쓸 때마다 반드시 검증합니다 | 항상 최신이어야 하는 HTML | "캐시하지 않는다"로 읽습니다 |
| `no-store` | 모든 캐시 | 어디에도 저장하지 않습니다 | 계좌 잔액, 개인 정보가 담긴 응답 | `no-cache`와 같은 뜻으로 씁니다 |
| `private` | 공유 캐시 | 브라우저만 저장할 수 있습니다 | 로그인한 사용자별 응답 | 암호화된다는 뜻으로 읽습니다 |
| `public` | 공유 캐시 | 인증이 걸린 응답이라도 저장해도 됩니다 | 인증 뒤에 있는 공용 자원 | 모든 응답에 붙여야 한다고 생각합니다 |
| `must-revalidate` | 모든 캐시 | 낡은 뒤에는 검증 없이 절대 쓰지 않습니다 | 틀린 값을 보여 주면 안 되는 응답 | 신선할 때도 검증한다고 생각합니다 |
| `immutable` | 브라우저 | 신선한 동안에는 새로 고침에도 검증하지 않습니다 | 이름에 해시가 든 파일 | 영원히 캐시된다고 생각합니다 |
| `stale-while-revalidate=N` | 모든 캐시 | 낡은 뒤 N초까지는 사본으로 답하고 뒤에서 갱신합니다 | 조금 늦어도 되는 API 응답 | 검증을 건너뛴다고 생각합니다 |

표에서 가장 자주 틀리는 것은 `no-cache`와 `no-store`입니다. `no-cache`는 캐시를 쓰되 매번 확인하라는 뜻이고, 저장 자체를 막는 것은 `no-store`뿐입니다.

## 설정 예 {#examples}

실무에서 가장 널리 쓰는 조합은 두 가지입니다. 파일 이름에 내용의 해시를 넣은 정적 파일은 **아주 길게**, 그 파일들을 가리키는 HTML은 **매번 검증**하게 합니다. 파일이 바뀌면 이름이 바뀌므로 오래된 사본이 쓰일 일이 없습니다.

```nginx title="nginx.conf"
# 이름에 해시가 든 파일: 1년 동안 묻지 않는다
location /assets/ {
    add_header Cache-Control "public, max-age=31536000, immutable";
}

# HTML: 저장하되 쓸 때마다 검증한다
location / {
    add_header Cache-Control "no-cache";
    etag on;
}
```

이 설정으로 `/assets/app.3f9a1c.css`를 받으면 응답 헤더는 다음과 같습니다. `Age`가 있으니 CDN을 거쳐 온 응답입니다.

```http title="응답 헤더"
HTTP/2 200
content-type: text/css; charset=utf-8
cache-control: public, max-age=31536000, immutable
etag: "3f9a1c-5e2b"
age: 86412
vary: Accept-Encoding
```

> [!IMPORTANT] 기억할 한 가지
> 바뀌는 주소에는 짧은 캐시를, 바뀌지 않는 주소에는 긴 캐시를 겁니다. 내용이 바뀔 때 주소도 바뀌게 만들면 무효화를 고민할 필요가 없습니다.

## 자주 하는 실수 {#mistakes}

1. **HTML에 긴 `max-age`를 겁니다.** 배포해도 사용자는 옛 HTML을 받고, 옛 HTML은 이미 지워진 파일을 가리킵니다. HTML에는 `no-cache`를 씁니다.
2. **이름이 그대로인 파일에 `immutable`을 붙입니다.** `/app.css`처럼 이름이 고정된 파일은 내용이 바뀌어도 브라우저가 묻지 않습니다. 해시가 든 이름에만 씁니다.
3. **`Vary`를 빠뜨립니다.** 같은 주소가 `Accept-Encoding`이나 `Accept-Language`에 따라 다른 본문을 돌려준다면 `Vary`에 그 헤더를 적어야 합니다. 빠뜨리면 CDN이 한국어 응답을 영어 사용자에게 줄 수 있습니다.
4. **로그인한 응답을 `public`으로 둡니다.** 사용자별 응답은 `private`이어야 합니다. 아니면 CDN이 한 사람의 페이지를 다른 사람에게 보여 줍니다.

> [!CAUTION]
> 4번은 성능 문제가 아니라 보안 사고입니다. CDN 뒤에 있는 서비스라면 사용자별 응답의 헤더부터 확인하세요.

더 읽을 거리로는 MDN의 [HTTP 캐싱 안내서](https://developer.mozilla.org/ko/docs/Web/HTTP/Guides/Caching)가 지시어별 예를 가장 자세히 싣고 있습니다.
