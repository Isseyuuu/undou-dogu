"""公開リポジトリに、内部資料・認証情報・個人情報が混ざっていないか調べる。標準ライブラリだけで動く。

使い方:
  python .githooks/check_public.py            今の全ファイル(CI 用)
  python .githooks/check_public.py --staged   コミットする内容(pre-commit)
  python .githooks/check_public.py --push     送るコミットすべて(pre-push。標準入力は Git が渡す)

氏名など、ここに書けない言葉は `.git/private-words`(1行に1つ)に置くと一緒に調べる。.git の中は送信されない。
見つけた中身は画面に出さず、ファイル名・行番号・種類だけを出す。名前自体に含まれるときは、名前も伏せる。
"""
import fnmatch
import re
import subprocess
import sys
from pathlib import Path

# 内部資料の名前。正本は非公開の affiliate-ops に置く
NAMES = ["CLAUDE*.md", "AGENTS.md", "HANDOFF*.md", "LAUNCH.md", "FROM_CODEX*.md", "FACTCHECK*.md",
         "VERIFIED_FACTS*.md", "content-plan*.csv", ".env", ".env.*", "*.key", "*.pem", "*.p12",
         "*.patch", "*.bundle", "*private-words*", "credentials*.json", "life_file.txt"]
DIRS = {"note", "note-monetization", "drafts", "decisions", "inbox", "reports", "status"}
ALLOWED = {".env.example"}

PATTERNS = {
    "API キー・トークン": r"AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}"
                  r"|sk-(?:ant-|proj-)?[A-Za-z0-9_-]{32,}|AIza[0-9A-Za-z_-]{35}|xox[baprs]-[A-Za-z0-9-]{10,}",
    "秘密鍵": r"-----BEGIN [A-Z ]*PRIVATE KEY",
    "認証情報の直書き": r"(?i)(?:access_?key|secret|password|passwd|api_?key|token)[\"']?\s*[:=]\s*[\"'][A-Za-z0-9+/_-]{16,}[\"']",
    "PC のユーザー名": r"(?i)[A-Z]:[\\/]+Users[\\/]+(?!Public\b|\*|<|%)[^\\/\s\"'`]+",
    "メールアドレス": r"[A-Za-z0-9._%+-]+@(?!(?:[A-Za-z0-9-]+\.)*example\.(?:com|org|net|jp)\b"
               r"|users\.noreply\.github\.com\b)(?:[A-Za-z0-9-]+\.)+(?:com|net|org|jp|io|dev|me|info)\b",
    "携帯電話番号": r"(?<![\d-])0[789]0-\d{4}-\d{4}(?![\d-])",
    "通知の宛先": r"ntfy\.sh/[A-Za-z0-9_-]{6,}",
}
ZERO = re.compile(r"^0+$")


def git(*args):
    return subprocess.run(["git", *args], check=True, stdout=subprocess.PIPE).stdout


def words():
    top = Path(git("rev-parse", "--show-toplevel").decode("utf-8").strip())
    common = Path(git("rev-parse", "--git-common-dir").decode("utf-8").strip())
    out = []
    for path in (common / "private-words", top / ".private-words"):
        if path.is_file():
            out += [w.strip() for w in path.read_text(encoding="utf-8-sig").splitlines() if w.strip()]
    return out


def check(name, data, private):
    parts = name.split("/")
    found = []
    if any(re.search(p, name) for p in PATTERNS.values()) or any(w in name for w in private):
        name = "(名前を伏せたファイル)"
        found.append((name, 0, "ファイル名に個人情報か認証情報"))
    if parts[-1] not in ALLOWED and (any(fnmatch.fnmatchcase(parts[-1].lower(), n.lower()) for n in NAMES)
                                     or DIRS & set(parts[:-1])):
        found.append((name, 0, "内部資料の名前・置き場所"))
    if b"\0" in data:
        return found
    for no, line in enumerate(data.decode("utf-8", "replace").splitlines(), 1):
        found += [(name, no, kind) for kind, pat in PATTERNS.items() if re.search(pat, line)]
        if any(w in line for w in private):
            found.append((name, no, "非公開の言葉"))
    return found


def names(raw):
    return [n.decode("utf-8", "replace") for n in raw.split(b"\0") if n]


def changed(commit):
    return names(git("diff-tree", "--root", "-r", "-m", "--no-commit-id", "--name-only", "--diff-filter=d", "-z", commit))


def targets(mode):
    """調べる (表示名, ファイル名, 中身) を返す。"""
    if mode == "--staged":
        for n in names(git("diff", "--cached", "--name-only", "--diff-filter=d", "-z")):
            yield n, git("show", ":" + n)
    elif mode == "--push":
        for line in sys.stdin:
            fields = line.split()
            if len(fields) != 4 or ZERO.match(fields[1]):
                continue  # ブランチの削除
            for commit in git("rev-list", fields[1], "--not", "--remotes").decode().split():
                for n in dict.fromkeys(changed(commit)):
                    yield n, git("show", f"{commit}:{n}")
    else:
        for n in names(git("ls-tree", "-r", "--name-only", "-z", "HEAD")):
            yield n, git("show", "HEAD:" + n)


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "--all"
    if mode not in ("--all", "--staged", "--push"):
        sys.exit(__doc__)
    private = words()
    found = sorted({hit for n, data in targets(mode) for hit in check(n, data, private)})
    for name, no, kind in found:
        print(f"{name}:{no}: {kind}" if no else f"{name}: {kind}")
    if found:
        sys.exit("公開リポジトリに出せないものがあるため止めました。内部資料は非公開の affiliate-ops に置いてください。")
    print("公開前の点検: 問題なし")


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    main()
