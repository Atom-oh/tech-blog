# blog.atomai.click

AWS와 Kubernetes 기술 글을 모은 정적 블로그. GitHub Pages(main 브랜치 루트)로 서비스합니다.

## 글 쓰기

1. `posts/<slug>.md`를 만듭니다. URL은 `https://blog.atomai.click/<slug>/`가 됩니다.

   ```
   ---
   title: "제목"
   date: 2026-10-20
   description: "목록과 검색 결과에 보일 한 문장"
   tags: eks, istio
   ---

   본문 (Markdown, 인라인 HTML 허용)
   ```

   같은 날짜에 올린 글의 순서를 정하려면 front matter에 `order: 정수`를 적습니다(선택, 없으면 0). 큰 값이 더 최신 글로 앞에 나옵니다.

2. 글의 주제를 그린 표지를 `assets/covers/<slug>.svg`에 넣습니다. 홈과 태그 목록에서 같은 이름의 파일을 자동으로 사용합니다. 작은 화면에서도 구분되도록 중심에 큰 그림을 두고, 기존 표지의 `viewBox="0 0 320 300"`과 넓은 배경을 참고하세요. 파일이 없으면 글 목록에는 텍스트만 표시됩니다.
3. `python3 build.py`로 HTML을 다시 만듭니다(`pip install markdown` 필요).
4. 표지와 생성된 파일(`<slug>/index.html`, `index.html`, `tags/`, `feed.xml`, `sitemap.xml`)을 함께 커밋합니다.

## 구조화 데이터

`build.py`는 글마다 `<head>`에 schema.org `TechArticle` JSON-LD를 하나 넣습니다. 제목, 설명, `date`, 저자 Atom, 표지와 영상 포스터가 들어갑니다. 내용을 고친 날을 밝히려면 front matter에 `updated: YYYY-MM-DD`를 적습니다. 본문에 직접 쓴 `application/ld+json`은 중복을 막기 위해 빌드에서 거부합니다.

본문의 `<video>`는 `aria-label`(영상 제목), 포스터, 저장소 안의 MP4가 있고 `posts/videos.json`에 측정값이 있을 때만 `VideoObject`로 연결됩니다. 영상을 추가한 글이 main에 병합된 뒤 `python3 video_metadata.py`(ffprobe 필요)로 길이와 main에 처음 올라간 시각을 기록하고 다시 빌드하세요. 외부 주소의 `<video>`는 연결하지 않습니다.

YouTube `<iframe>`은 `title`, `data-poster`(저장소 안의 포스터), `posts/videos.json`의 `https://youtu.be/<id>` 항목이 모두 있을 때 `embedUrl`로 연결합니다. 캡션에 MP4 링크가 있으면 `contentUrl`로 함께 넣습니다(YouTube 페이지 주소는 `contentUrl`에 넣지 않습니다). 링크한 MP4가 플레이어의 영상과 다른 판(예: 해설을 입히기 전의 무음본)이면 `<a data-other-cut>`로 표시해 `contentUrl`에서 뺍니다. 길이는 올린 원본 MP4를 ffprobe로 잰 값을 적고(IFrame Player API의 `getDuration()`과 1초 넘게 다르면 다른 영상입니다), `uploadDate`는 그 영상 내용을 처음 게시한 시각을 적습니다. `data-poster`는 검색 정보용이며 YouTube 플레이어 화면은 바꾸지 않습니다.

`layout: standalone` 글은 직접 쓴 `<slug>/index.html`을 그대로 두고, 같은 JSON-LD 한 줄만 `<link rel="canonical">` 바로 뒤에 넣습니다. 다시 빌드하면 그 줄만 새로 씁니다. 페이지의 `<h1>`이 front matter `title`과 같아야 하고, 페이지에 직접 쓴 schema.org 마크업이 있으면 빌드가 멈춥니다.

생성된 HTML은 직접 고치지 말고 `posts/`나 `build.py`, `assets/style.css`를 고친 뒤 다시 빌드합니다.

## 본문에서 쓸 수 있는 스타일

- `<p class="lead">`: 도입 문단
- `<div class="callout">`, `callout warn`, `callout bad`: 첫 `<strong>`이 제목
- `<nav class="toc" markdown="1">`: 목차 (안에 Markdown 사용 가능)
- `<figure class="video"><video ...></video><figcaption>`: 영상

## 미리 보기

```
python3 build.py && python3 -m http.server 8080
```

생성된 HTML의 영상·이미지·스타일과 내부 링크는 페이지 위치를 기준으로 한 상대 경로를 사용합니다. 페이지 사이 링크는 canonical URL처럼 `/`로 끝나며 `index.html`을 붙이지 않습니다. HTML 파일을 직접 열어도 영상 경로는 유지되지만, 페이지 링크는 본문 대신 폴더를 엽니다. 페이지 이동과 자막까지 확인하려면 위 HTTP 미리보기 서버를 사용하세요.
