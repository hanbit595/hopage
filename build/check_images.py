"""
사진 파일 없음 검사 (build/all.py 마지막 단계, 읽기 전용)

1) public/ 의 모든 HTML·CSS 가 가리키는 이미지가 실제로 있는지 본다.
   - img src·srcset, source srcset, data-src, video poster, style 의 background(-image) url(...),
     og:image·twitter:image, 아이콘(link rel=icon 등), CSS 파일의 url(...)
   - 주소 해석: 사이트 주소(https://hanbitinnotech.com/…)·/로 시작하는 주소·../ 상대주소, %인코딩(한글·공백) 풀기
   - GitHub Pages 는 대소문자를 가린다 → 대소문자까지 똑같은 파일이 있어야 통과(대소문자만 다르면 "대소문자 다름")
2) cms/(국·영) 모든 게시판 글(초안 제외)의 사진 칸(thumbnail·gallery·image 등)과 본문 이미지의 원본이 저장소에 있는지 본다.
   (원본이 없어도 확대본 large-{이름}.jpg 가 있으면 빌드가 축소본을 만들 수 있으므로 통과)

문제가 하나라도 있으면 한국어로 목록을 보여 주고 종료코드 1(빌드 중단).
    python build/check_images.py            (site/ 폴더에서)
"""
import html
import re
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

SITE = Path(__file__).resolve().parent.parent
PUBLIC = SITE / "public"
CMS = SITE / "cms"
IMG_EXT = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".bmp", ".ico", ".avif")
HOST = re.compile(r"^(?:https?:)?//(?:www\.)?hanbitinnotech\.com", re.I)

ATTR_RES = [
    re.compile(r"<img\b[^>]*?\s(?:src|data-src|data-original|data-lazy-src)\s*=\s*[\"']([^\"']+)[\"']", re.I),
    re.compile(r"<(?:img|source)\b[^>]*?\s(?:srcset|data-srcset)\s*=\s*[\"']([^\"']+)[\"']", re.I | re.S),
    re.compile(r"<video\b[^>]*?\sposter\s*=\s*[\"']([^\"']+)[\"']", re.I),
    re.compile(r"<input\b[^>]*?type=[\"']image[\"'][^>]*?\ssrc\s*=\s*[\"']([^\"']+)[\"']", re.I),
    re.compile(r"<meta\b[^>]*?(?:property|name)\s*=\s*[\"'](?:og:image|twitter:image)[\"'][^>]*?content\s*=\s*[\"']([^\"']+)[\"']", re.I),
    re.compile(r"<meta\b[^>]*?content\s*=\s*[\"']([^\"']+)[\"'][^>]*?(?:property|name)\s*=\s*[\"'](?:og:image|twitter:image)[\"']", re.I),
    re.compile(r"<link\b[^>]*?rel\s*=\s*[\"'][^\"']*(?:icon|image_src)[^\"']*[\"'][^>]*?href\s*=\s*[\"']([^\"']+)[\"']", re.I),
]
SRCSET_ATTR = 1   # ATTR_RES 순번: srcset 은 쉼표로 나뉜 여러 주소
CSS_URL = re.compile(r"url\(\s*([\"']?)([^\"')]+)\1\s*\)", re.I)
STYLE_ATTR = re.compile(r"\sstyle\s*=\s*\"([^\"]*)\"|\sstyle\s*=\s*'([^']*)'", re.I)
STYLE_TAG = re.compile(r"<style\b[^>]*>(.*?)</style>", re.I | re.S)
SCRIPT_TAG = re.compile(r"<script\b[^>]*>.*?</script>", re.I | re.S)
COMMENT = re.compile(r"<!--.*?-->", re.S)


def all_files(root: Path):
    """public 안 모든 파일의 정확한 경로(대소문자 그대로) 집합과 소문자 → 실제 경로 사전."""
    exact = {f.relative_to(root).as_posix() for f in root.rglob("*") if f.is_file()}
    lower = {}
    for p in exact:
        lower.setdefault(p.lower(), p)
    return exact, lower


def resolve(url: str, base_dir: str):
    """주소 → public 안 경로(posix). 사이트 밖·data: 등은 None."""
    u = html.unescape(url.strip())
    if not u or u.startswith(("data:", "blob:", "javascript:", "#", "about:", "mailto:", "tel:")) or "{{" in u or "${" in u:
        return None
    if HOST.match(u):
        u = HOST.sub("", u) or "/"
    elif re.match(r"^(?:[a-z][a-z0-9+.-]*:)?//", u, re.I):
        return None   # 다른 사이트
    parts = urlsplit(u)
    path = unquote(parts.path)
    if not path:
        return None
    if path.startswith("/"):
        segs = path.lstrip("/").split("/")
    else:
        segs = (base_dir.split("/") if base_dir else []) + path.split("/")
    out = []
    for s in segs:
        if s in ("", "."):
            continue
        if s == "..":
            if not out:
                return "\0밖"   # public 밖으로 나가는 상대주소
            out.pop()
        else:
            out.append(s)
    return "/".join(out)


def check_public():
    exact, lower = all_files(PUBLIC)
    problems, pages, refs = [], 0, 0

    def judge(where, url, target, kind):
        nonlocal refs
        refs += 1
        if target is None:
            return
        if target == "\0밖":
            problems.append((where, url, "상대주소(../)가 사이트 밖을 가리킴"))
        elif target in exact:
            return
        elif target.endswith("/") or target in ("", "index.html"):
            return
        elif target.lower() in lower:
            problems.append((where, url, f"대소문자 다름(실제: {lower[target.lower()]})"))
        else:
            stem = target.rsplit(".", 1)[0].lower()
            alt = [p for k, p in lower.items() if k.rsplit(".", 1)[0] == stem and k != target.lower()]
            problems.append((where, url, f"확장자 다름(실제: {alt[0]})" if alt else "파일 없음"))

    for f in sorted(PUBLIC.rglob("*")):
        if not f.is_file():
            continue
        rel = f.relative_to(PUBLIC).as_posix()
        base = rel.rsplit("/", 1)[0] if "/" in rel else ""
        ext = f.suffix.lower()
        if ext in (".html", ".htm"):
            if rel.startswith("uploads/sim/"):
                continue   # 시뮬레이션 3D 로더(사진은 압축 꾸러미 안에 data: 로 들어 있음)
            pages += 1
            t = f.read_text(encoding="utf-8", errors="ignore")
            t = COMMENT.sub("", t)
            styles = STYLE_TAG.findall(t)
            t_noscript = SCRIPT_TAG.sub("", t)
            for i, rx in enumerate(ATTR_RES):
                for m in rx.finditer(t_noscript):
                    v = m.group(1)
                    urls = [c.strip().split()[0] for c in v.split(",") if c.strip()] if i == SRCSET_ATTR else [v]
                    for u in urls:
                        judge(rel, u, resolve(u, base), "img")
            # 게시판 목록 카드(좌측 1건·우측 6건)에 사진이 아예 없는 경우(축소본을 못 찾으면 틀이 사진 칸을 빼 버림)
            for card in re.findall(r'<div class="(?:webzine_left|right_item)">\s*<a\b[^>]*>(.*?)</a>', t_noscript, re.S):
                if "<img" not in card:
                    tit = re.search(r"<(?:h2|p class=\"tit\")>(.*?)</", card, re.S)
                    refs += 1
                    problems.append((rel, html.unescape(tit.group(1).strip()) if tit else "(제목 없음)", "목록 카드 사진 없음(축소본·원본을 찾지 못함)"))
            for m in STYLE_ATTR.finditer(t_noscript):
                for c in CSS_URL.finditer(html.unescape(m.group(1) or m.group(2) or "")):
                    judge(rel, c.group(2), resolve(c.group(2), base), "style")
            for s in styles:
                for c in CSS_URL.finditer(s):
                    judge(rel, c.group(2), resolve(c.group(2), base), "style")
        elif ext == ".css":
            t = f.read_text(encoding="utf-8", errors="ignore")
            t = re.sub(r"/\*.*?\*/", "", t, flags=re.S)
            for c in CSS_URL.finditer(t):
                u = c.group(2)
                if urlsplit(u).path.lower().endswith(IMG_EXT):
                    judge(rel, u, resolve(u, base), "css")
    return pages, refs, problems


def check_cms():
    """cms 글(초안 제외)의 사진 칸·본문 이미지 원본이 저장소(static/·uploads/)에 있는지."""
    roots = {"static": SITE / "static", "uploads": SITE / "uploads"}
    exact = {}
    for name, root in roots.items():
        if root.is_dir():
            exact[name] = {f.relative_to(root).as_posix() for f in root.rglob("*") if f.is_file()}
    problems, refs = [], 0
    # optimize.py 가 1MB 넘는 불투명 PNG 를 JPEG 로 바꾸고 이름을 바꾼 기록(빌드가 본문 주소를 이 표로 바꿔 씀)
    try:
        import json
        renames = {k.lower(): v for k, v in json.loads((SITE / "content" / "renames.json").read_text(encoding="utf-8")).items()}
    except (OSError, ValueError):
        renames = {}
    field =re.compile(r"^\s*(?:-\s+|(?:thumbnail|image|photo|og_image|cover|thumb)\s*:\s*)['\"]?(/[^'\"\s]+\.(?:jpe?g|png|gif|webp|svg|bmp))['\"]?\s*$", re.I | re.M)
    body_img = re.compile(r"<img[^>]+src=[\"']([^\"']+)[\"']|!\[[^\]]*\]\(([^)\s]+)", re.I)
    for f in sorted(CMS.rglob("*.md")):
        t = f.read_text(encoding="utf-8", errors="ignore")
        if re.search(r"^draft:\s*true", t, re.M):
            continue
        where = f.relative_to(SITE).as_posix()
        urls = [m.group(1) for m in field.finditer(t)] + [m.group(1) or m.group(2) for m in body_img.finditer(t)]
        for u in urls:
            p = resolve(u, "")
            if not p or p == "\0밖" or not p.lower().endswith(IMG_EXT):
                continue
            refs += 1
            if p.startswith("uploads/"):
                name, rel = "uploads", p[len("uploads/"):]
            else:
                name, rel = "static", renames.get(p.lower(), p)
            files = exact.get(name, set())
            if rel in files:
                continue
            d, fn = rel.rsplit("/", 1) if "/" in rel else ("", rel)
            large = (d + "/" if d else "") + f"large-{fn.rsplit('.', 1)[0]}.jpg"
            if large in files:
                continue
            low = {x.lower(): x for x in files if x.lower() == rel.lower()}
            problems.append((where, u, f"대소문자 다름(실제: {low[rel.lower()]})" if low else "원본·확대본 모두 없음"))
    return refs, problems


def main():
    if not PUBLIC.is_dir():
        print("사진 검사: public/ 이 없습니다. build.py 를 먼저 실행하세요.")
        return 1
    pages, refs, p1 = check_public()
    crefs, p2 = check_cms()
    print(f"사진 검사: 페이지 {pages}개·이미지 참조 {refs}개(public), cms 사진 참조 {crefs}개")
    if not p1 and not p2:
        print("  사진 검사 통과(빠진 사진 0개)")
        return 0
    print(f"오류: 사진 파일이 없거나 경로가 틀린 곳이 {len(p1) + len(p2)}개 있습니다. 아래 목록을 고친 뒤 다시 빌드하세요.")
    for where, u, why in (p1 + p2)[:200]:
        print(f"  - {where}: {u}  → {why}")
    if len(p1) + len(p2) > 200:
        print(f"  … 외 {len(p1) + len(p2) - 200}개")
    return 1


if __name__ == "__main__":
    sys.exit(main())
