import argparse
import re
import subprocess
import sys
from pathlib import Path

REQUIRED_SECTIONS = [
    ("요청 원문", r"^#+\s*요청 원문"),
    ("1-A. 새로 추가한 부분", r"^#+\s*1-A\b"),
    ("1-M. 기존 기능을 수정한 부분", r"^#+\s*1-M\b"),
    ("1-D. 삭제한 부분", r"^#+\s*1-D\b"),
    ("2. 범위 밖", r"^#+\s*2\.\s*범위 밖"),
    ("3. 검증", r"^#+\s*3\.\s*검증"),
    ("4. 위험과 롤백", r"^#+\s*4\.\s*위험"),
    ("5. 리뷰 우선순위", r"^#+\s*5\.\s*리뷰 우선순위"),
]

ITEM_HEADING = re.compile(r"^#{3,5}\s*([AMD]\d+)\.\s*(.*)$", re.M)
SECTION_HEADING = re.compile(r"^#{1,3}\s", re.M)
PLACEHOLDER = re.compile(r"<[^<>\n]*[가-힣][^<>\n]*>")
VERIFY_ROW = re.compile(r"^\|\s*(V\d+)\s*\|(.*)$", re.M)
REF = re.compile(r"\[([AMD]\d+)\]")
VERIFY_REF = re.compile(r"\bV\d+\b")


def git(repo, *args):
    out = subprocess.run(
        ["git", "-C", repo, *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if out.returncode != 0:
        sys.exit(f"git {' '.join(args)} 실패: {out.stderr.strip()}")
    return out.stdout


def changed_files(repo, base, head):
    rows = []
    for line in git(repo, "diff", "--name-status", "-M", f"{base}...{head}").splitlines():
        parts = line.split("\t")
        status = parts[0][0]
        rows.append((status, parts[1:]))
    return rows


def item_blocks(body):
    matches = list(ITEM_HEADING.finditer(body))
    blocks = {}
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(body)
        nxt = SECTION_HEADING.search(body, m.end())
        if nxt and nxt.start() < end:
            end = nxt.start()
        blocks[m.group(1)] = body[m.start():end]
    return blocks


def section_text(body, pattern):
    m = re.search(pattern, body, re.M)
    if not m:
        return ""
    nxt = SECTION_HEADING.search(body, m.end())
    return body[m.start(): nxt.start()] if nxt else body[m.start():]


def main():
    ap = argparse.ArgumentParser(description="agent-pr 양식의 PR 본문을 diff와 대조해 점검한다.")
    ap.add_argument("--body", required=True, help="PR 본문 마크다운 파일")
    ap.add_argument("--base", required=True, help="base 브랜치 또는 커밋")
    ap.add_argument("--head", default="HEAD", help="head 브랜치 또는 커밋 (기본 HEAD)")
    ap.add_argument("--repo", default=".", help="저장소 경로 (기본 현재 폴더)")
    args = ap.parse_args()

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    body = Path(args.body).read_text(encoding="utf-8")
    body_norm = body.replace("\\", "/")
    errors, warnings = [], []

    for name, pattern in REQUIRED_SECTIONS:
        if not re.search(pattern, body, re.M):
            errors.append(f"섹션 없음: '{name}' (해당 사항이 없으면 섹션은 두고 '없음'이라고 적는다)")

    for ph in sorted(set(PLACEHOLDER.findall(body))):
        errors.append(f"템플릿 자리표시가 남아 있음: {ph}")

    blocks = item_blocks(body)
    if not blocks:
        errors.append("변경 항목(A1, M1, D1 형식의 #### 제목)이 하나도 없음")

    d_section = section_text(body, r"^#+\s*1-D\b")
    a_section = section_text(body, r"^#+\s*1-A\b")

    for status, paths in changed_files(args.repo, args.base, args.head):
        path = paths[-1]
        if path not in body_norm:
            errors.append(f"diff에 있지만 본문에 없는 파일: {path} ({status})")
            continue
        if status == "D" and path not in d_section:
            errors.append(f"삭제된 파일이 1-D 섹션에 없음: {path}")
        if status == "A" and path not in a_section:
            warnings.append(f"새 파일이 1-A 섹션에 없음 (다른 항목의 일부라면 무시): {path}")
        if status == "R" and paths[0] not in body_norm:
            warnings.append(f"이름이 바뀐 파일의 예전 경로가 본문에 없음: {paths[0]} → {path}")

    verify_rows = {m.group(1): m.group(2) for m in VERIFY_ROW.finditer(body)}
    for vid, row in verify_rows.items():
        if not any(mark in row for mark in ("✅", "❌", "⚠️")):
            errors.append(f"검증 {vid}의 상태가 ✅ / ❌ / ⚠️ 중 하나가 아님")

    for iid, block in blocks.items():
        if "근거" not in block:
            errors.append(f"{iid}: '근거'가 없음")
        elif "출발점" not in block:
            errors.append(f"{iid}: 근거의 '출발점'(요청 원문 또는 다른 항목 ID)이 없음")
        else:
            start = next((l for l in block.splitlines() if "출발점" in l), "")
            if "요청 원문" not in start and not REF.search(start):
                errors.append(f"{iid}: 출발점이 [요청 원문]이나 다른 항목 ID로 이어지지 않음")
        for ref in REF.findall(block):
            if ref not in blocks:
                errors.append(f"{iid}: 존재하지 않는 항목 [{ref}]을 참조함")
        if iid.startswith("M") and not ("변경 전" in block and "변경 후" in block):
            errors.append(f"{iid}: 수정 항목에 '변경 전 동작'과 '변경 후 동작'이 없음")
        if iid.startswith("D") and "삭제해도 안전한 이유" not in block:
            errors.append(f"{iid}: 삭제 항목에 '삭제해도 안전한 이유'가 없음")
        verify_line = next((l for l in block.splitlines() if "검증" in l and "**" in l), "")
        if not verify_line:
            warnings.append(f"{iid}: '검증' 줄이 없음")
        for vid in VERIFY_REF.findall(verify_line):
            if vid not in verify_rows:
                errors.append(f"{iid}: 검증 표에 없는 {vid}를 참조함")

    for e in errors:
        print(f"ERROR  {e}")
    for w in warnings:
        print(f"WARN   {w}")
    if not errors and not warnings:
        print("OK  본문이 diff의 모든 파일을 다루고 필수 항목을 갖췄다.")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
