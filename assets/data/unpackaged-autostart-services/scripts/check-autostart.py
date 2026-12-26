#!/usr/bin/env python3
"""List what starts by itself on an RPM-based server and say where each piece comes from. Read-only.

  sudo python3 -I check-autostart.py              this server
  sudo python3 -I check-autostart.py --root /mnt  a mounted copy of another server's disk (run it on a server you trust)

Every item gets an origin for its settings file and for each file it runs:
  패키지 소속    recorded by an installed package, and the content still matches the record
  패키지 밖      no installed package recorded it. This is NOT a verdict of malice: your own tools look the same
  내용이 바뀜    recorded by a package, but the content differs from the record
  확인 불가      could not be read or resolved. Never treat it as normal
Exit status: 0 everything is package-owned, 10 something is outside a package or changed, 30 nothing like that but something could not be checked.

Looks at: systemd units, drop-ins and generators (system and every user), cron, at, rc.local, cloud-init scripts that run at every boot.
Does not look at: shell profiles, udev rules, kernel modules, PAM, ld.so.preload, containers, desktop autostart, or programs started by those files.
It trusts the kernel, Python, rpm and the rpm database it runs with, so on a server whose root was taken its answer can be forged. Use --root then."""
import argparse, glob, hashlib, json, os, pwd, re, shlex, stat, subprocess, sys, time

PKG, OUT, MOD, UNK = "패키지 소속", "패키지 밖", "내용이 바뀜", "확인 불가"
SYSTEM = ["/etc/systemd/system.control", "/run/systemd/system.control", "/run/systemd/transient", "/run/systemd/generator.early", "/etc/systemd/system", "/etc/systemd/system.attached",
          "/run/systemd/system", "/run/systemd/system.attached", "/run/systemd/generator", "/usr/local/lib/systemd/system", "/usr/lib/systemd/system", "/run/systemd/generator.late"]
USER = ["/etc/systemd/user", "/etc/xdg/systemd/user", "/run/systemd/user", "/usr/local/share/systemd/user", "/usr/share/systemd/user", "/usr/local/lib/systemd/user", "/usr/lib/systemd/user"]
HOME = [".config/systemd/user.control", ".config/systemd/user", ".local/share/systemd/user"]
SUFFIX = (".service", ".timer", ".socket", ".path", ".mount", ".automount", ".swap", ".target", ".slice")
RUNNER = re.compile(r"^((ba|da|z|k|c|tc|a|bru)?sh|python[\d.]*|perl[\d.]*|ruby|node|php|lua|env|nice|ionice|timeout|flock|sudo|su|runuser|setpriv|setsid|nohup|chroot|systemd-run|run-parts|xargs)$")
PATHS = re.compile(r"(?<![\w.%$}/-])/[\w@%+=:,.~/-]+")


class Disk:
    """File access below a root directory. Symbolic links are followed inside that root, as the inspected server would."""
    def __init__(self, root="/"): self.root, self.cache = root.rstrip("/"), {}
    def host(self, p): return self.root + p
    def real(self, p, last=True, depth=0):
        """Path without symbolic links. last=False keeps the final component as it is."""
        if depth > 40: raise OSError(40, "too many symbolic links", p)
        parts, cur = [x for x in p.split("/") if x not in ("", ".")], ""
        for i, x in enumerate(parts):
            if x == "..": cur = os.path.dirname(cur) if cur else ""; continue
            nxt = f"{cur}/{x}"
            if i == len(parts) - 1 and not last: return nxt
            if nxt not in self.cache:
                try: self.cache[nxt] = os.readlink(self.host(nxt))
                except OSError as e:
                    if e.errno in (13, 1): raise
                    self.cache[nxt] = None
            link = self.cache[nxt]
            cur = nxt if link is None else self.real(link if link.startswith("/") else f"{cur}/{link}", True, depth + 1).rstrip("/")
        return cur or "/"
    def ls(self, p):
        """Names in a directory. A missing directory is empty; an unreadable one raises."""
        try: return sorted(os.listdir(self.host(self.real(p))))
        except (FileNotFoundError, NotADirectoryError): return []
    def open(self, p):
        """Only regular files are opened, and never through a link swapped in meanwhile: a named pipe must not hang the check."""
        path = self.host(self.real(p))
        if not stat.S_ISREG(os.lstat(path).st_mode): raise OSError(22, "일반 파일이 아님", p)      # opening a device can have effects
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_CLOEXEC)
        if not stat.S_ISREG(os.fstat(fd).st_mode): os.close(fd); raise OSError(22, "일반 파일이 아님", p)
        return os.fdopen(fd, "rb")
    def read(self, p, limit=1 << 20):
        """Text of a settings file. Anything larger than 1 MiB is refused, which callers report as 확인 불가."""
        with self.open(p) as f: data = f.read(limit + 1)
        if len(data) > limit: raise OSError(27, "설정 파일이 너무 큼", p)
        return data
    def digest(self, p, kind):
        h = hashlib.new(kind)
        with self.open(p) as f:
            for block in iter(lambda: f.read(1 << 20), b""): h.update(block)
        return h.hexdigest()
    def exists(self, p):
        """True or False only when that is certain; raises when the answer is hidden by permissions."""
        try: os.lstat(self.host(self.real(p))); return True
        except (FileNotFoundError, NotADirectoryError): return False
    def isfile(self, p, content=False):
        try: st = os.lstat(self.host(self.real(p))); return stat.S_ISREG(st.st_mode) and (st.st_size > 0 or not content)
        except FileNotFoundError: return False
        except OSError: return content      # hidden by permissions: let origin() say so


class Packages:
    """path -> [(package, recorded digest, link target, flags)] read once from the rpm database."""
    def __init__(self, disk):
        self.disk, self.files, self.error = disk, {}, None
        cmd = ["rpm"] + (["--root", disk.root] if disk.root else []) + ["-qa", "--qf", "[%{=NAME}\\t%{FILENAMES}\\t%{FILEDIGESTS}\\t%{FILELINKTOS}\\t%{FILEFLAGS}\\n]"]
        try: r = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="surrogateescape", timeout=300)
        except (OSError, subprocess.TimeoutExpired) as e: self.error = f"rpm을 실행하지 못함: {e}"; return
        if r.returncode or not r.stdout.strip(): self.error = "rpm 패키지 기록을 읽지 못함" + (f": {r.stderr.strip()[:120]}" if r.stderr.strip() else ""); return
        for line in r.stdout.splitlines():
            f = line.split("\t")
            if len(f) != 5: continue
            try: key = disk.real(f[1], last=False)      # packages record /lib/..., the file lives in /usr/lib/...
            except OSError: key = f[1]
            self.files.setdefault(key, []).append((f[0], f[2], f[3], int(f[4]) if f[4].isdigit() else 0))
        if len(self.files) < 100: self.error = f"rpm 패키지 기록에서 파일을 {len(self.files)}개밖에 읽지 못함"      # an unparsed answer must not turn everything into "outside a package"

    def origin(self, path):
        """(class, note) for a regular file, after following symbolic links."""
        if self.error: return UNK, self.error
        try: real = self.disk.real(path); st = os.lstat(self.disk.host(real))
        except FileNotFoundError: return UNK, "가리키는 파일이 없음"
        except OSError as e: return UNK, f"읽지 못함({e.strerror})"
        if not stat.S_ISREG(st.st_mode): return UNK, "일반 파일이 아님"
        records = self.files.get(real)
        if not records: return OUT, ""
        kinds = {32: "md5", 40: "sha1", 64: "sha256", 96: "sha384", 128: "sha512"}; known = [r for r in records if len(r[1]) in kinds]
        try:
            for name, digest, _, _ in known:
                if self.disk.digest(real, kinds[len(digest)]) == digest: return PKG, name
        except OSError as e: return UNK, f"{records[0][0]} 소속이지만 내용을 읽지 못함({e.strerror})"
        if known: return MOD, known[0][0] + (", 설정 파일로 표시된 파일" if known[0][3] & 1 else "")
        return (MOD, records[0][0] + ", 원래는 링크") if records[0][2] else (UNK, f"{records[0][0]} 소속이지만 내용 기록이 없음")


class Check:
    def __init__(self, root="/"):
        self.disk = Disk(root); self.pkg = Packages(self.disk); self.items, self.done = [], {}

    def origin(self, path):
        if path not in self.done:
            c, note = self.pkg.origin(path)
            try: when = time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime(os.stat(self.disk.host(self.disk.real(path))).st_mtime))
            except OSError: when = ""
            self.done[path] = {"path": path, "origin": c, "note": note, "modified": when}
        return dict(self.done[path])

    def unreadable(self, kind, path, e): self.items.append({"name": path, "kind": kind, "starts": "모름", "settings": [{"path": path, "origin": UNK, "note": f"읽지 못함({getattr(e, 'strerror', None) or e})", "modified": ""}], "runs": []})
    def ls(self, kind, path):
        try: return self.disk.ls(path)
        except (OSError, ValueError) as e: self.unreadable(kind, path, e); return []

    def command(self, text, *args, **kw):
        """One entry the parser stumbles over becomes "unknown"; it must not end the report."""
        try: return self.parse(text, *args, **kw)
        except OverflowError: return [{"path": text.strip()[:120], "origin": UNK, "note": "명령이 너무 길어 해석하지 않음", "modified": ""}]
        except Exception as e: return [{"path": text.strip()[:120], "origin": UNK, "note": f"명령을 해석하다 오류({type(e).__name__})", "modified": ""}]

    def parse(self, text, home, trusted, shell=False):
        """Files one command line runs. `trusted`: the text itself comes from an unchanged package file."""
        def short(t):      # checked again after each expansion: a long home folder makes a short command long
            if len(t) > 16384: raise OverflowError
            return t
        text = short(text).strip().replace("%%", "\0"); text = short(text.replace("%h", home or "/root"))
        if home: text = re.sub(r"(?<![\w/])~(?=/)|\$\{?HOME\}?", lambda _: home, text); short(text)
        def unknown(note, path=""): return [{"path": path or text.replace("\0", "%")[:120], "origin": UNK, "note": note, "modified": ""}]
        at = False
        if not shell:
            m = re.match(r"[@\-:+!|]*", text); at = "@" in m[0]; text = text[m.end():].strip()
        try: words = shlex.split(text)
        except ValueError: words = text.split() if shell else []
        while shell and words and re.match(r"^[A-Za-z_]\w*=", words[0]): words.pop(0)
        if not words: return unknown("명령을 해석하지 못함") if text else []
        exe = words[0].replace("\0", "%"); found = []
        if re.search(r"[$%`]", exe): return unknown("실행할 때 정해지는 경로")
        if "/" not in exe:
            hits = [f"{d}/{exe}" for d in ("/usr/local/sbin", "/usr/local/bin", "/usr/sbin", "/usr/bin") if self.disk.isfile(f"{d}/{exe}")]
            if not hits: return [] if trusted or shell and exe in ("[", "test", "cd", "exec", "if", "for", "while", ":", ".", "source", "echo", "export", "set", "umask", "sleep") and PATHS.search(text) is None else unknown("명령의 위치를 찾지 못함")
            exe = hits[0]
        if exe.startswith("/"): found.append(exe)
        rest = " ".join(words[2 if at else 1:]); runner = shell or RUNNER.match(os.path.basename(exe))
        if runner:      # bash /opt/x.sh runs a package's bash, but the program is /opt/x.sh
            found += [p for p in PATHS.findall(rest) if not p.startswith(("/dev/", "/proc/", "/sys/")) and self.disk.isfile(p, True)]      # an empty marker file runs nothing
        out = []
        for p in dict.fromkeys(found):
            o = self.origin(p)
            if trusted and o["note"] == "가리키는 파일이 없음": continue      # an optional program of the package that is not installed
            out.append(o)
        if runner and not trusted and not shell and len(found) < 2: out += unknown("스크립트나 셸 명령을 파일로 따라가지 못함", rest.replace("\0", "%")[:120] or exe)
        if runner and not trusted and ("$(" in rest or "`" in rest or any("/" in w[m.start():] for w in rest.split() for m in [re.search("[$%]", w)] if m)): out += unknown("실행할 때 정해지는 경로가 섞여 있음", rest.replace("\0", "%")[:120])
        return out

    def lines(self, path):
        """Logical lines of a unit file, joined the way systemd does: a comment never continues, and one inside a continued line is dropped."""
        out, held = [], []      # pieces are joined once per line, so many short continuations stay cheap
        for l in re.split(r"\n\r?\0?|\r\n?\0?|\0", self.disk.read(path).decode("utf-8", "replace")):
            if l.lstrip(" \t")[:1] in ("#", ";"): continue
            if (len(l) - len(l.rstrip("\\"))) % 2: held.append(l[:-1] + " "); continue
            out.append("".join(held + [l]).strip()); held = []
        return out + ["".join(held).strip()]

    def values(self, path, key):
        return [m[1] for m in (re.match(rf"(?:{key})[ \t]*=[ \t]*(\S.*)$", l) for l in self.lines(path)) if m]

    def units(self, dirs, kind, home=None, linger=None):
        main, drop, wanted, timers = {}, {}, set(), {}
        for d in dirs:
            for n in self.ls(kind, d):
                p = f"{d}/{n}"
                if n.endswith((".wants", ".requires", ".upholds")): wanted.update(self.ls(kind, p))
                elif n.endswith(".d") and not (n.endswith(".scope.d") and d.endswith("/transient")): drop.setdefault(n[:-2], []).extend(f"{p}/{c}" for c in self.ls(kind, p) if c.endswith(".conf"))      # a transient scope only describes something already running, such as a container
                elif n.endswith(SUFFIX): main.setdefault(n, []).append(p)
        real = {}
        for n, ps in main.items():
            try: real[n] = self.disk.real(ps[0])
            except OSError as e: self.unreadable(kind, ps[0], e)
        for n in list(real):      # aliases such as dbus.service -> dbus-broker.service
            base = os.path.basename(real[n])
            if base != n and base in real and real[base] == real[n]:
                if n in wanted: wanted.add(base)
                drop.setdefault(base, []).extend(drop.pop(n, [])); del real[n]
        def template(n): return re.sub(r"@[^@]*(\.\w+)$", r"@\1", n)
        wanted |= {template(n) for n in wanted}
        for n in real:
            if n.endswith((".timer", ".path", ".socket")) and n in wanted:
                try: m = self.values(real[n], "Unit|Service")
                except OSError: m = None
                timers[m[-1 if n.endswith(".socket") else 0] if m else n.rsplit(".", 1)[0] + ".service"] = n
        when = "부팅 때" if home is None and kind == "시스템" else "부팅 때(linger)" if linger else "로그인할 때"
        for n in sorted(set(real) | set(drop)):
            if real.get(n) == "/dev/null": continue
            settings, runs, trusted_all = [], [], True
            for p in ([real[n]] if n in real else []) + drop.get(n, []):
                o = self.origin(p); settings.append(o); ok = o["origin"] == PKG; trusted_all &= ok
                try: lines = self.values(p, r"Exec\w+")
                except OSError as e: settings.append({"path": p, "origin": UNK, "note": f"내용을 읽지 못함({e.strerror})", "modified": ""}); continue
                for c in lines: runs += self.command(c, home, ok)
            if not settings: continue
            if n in real and settings[0]["origin"] != PKG and len(main[n]) > 1 and self.origin(main[n][1])["origin"] in (PKG, MOD): settings[0]["note"] = f"{main[n][1]} 대신 쓰임"
            if settings[0]["path"].startswith("/run/systemd/generator"): settings[0]["note"] = "부팅할 때마다 새로 만들어짐"
            starts = when if n in wanted else f"{timers[n]}가 부름" if n in timers else when if n not in real else "켜는 링크 없음, 다른 유닛이 부를 수 있음"
            self.items.append({"name": n, "kind": kind, "starts": starts, "settings": settings, "runs": list({r["path"]: r for r in runs}.values())})

    def script(self, kind, path, starts): self.items.append({"name": path, "kind": kind, "starts": starts, "settings": [], "runs": [self.origin(path)]})

    def cron(self, path, user_column, skip=5):
        o = self.origin(path); runs = []
        try: text = self.disk.read(path).decode("utf-8", "replace")
        except OSError as e: text = ""; runs.append({"path": path, "origin": UNK, "note": f"내용을 읽지 못함({e.strerror})", "modified": ""})
        for line in text.split("\n"):
            line = line.strip()
            if not line or line[0] == "#" or re.match(r"^[A-Za-z_]\w*\s*=", line): continue
            f = line.split(None, (1 if line[0] == "@" else skip) + user_column)
            runs += self.command(f[-1], None, o["origin"] == PKG, shell=True)
        self.items.append({"name": path, "kind": "cron", "starts": "정해진 때", "settings": [o], "runs": list({r["path"]: r for r in runs}.values())})

    def wrong_place(self):
        """Why the files seen here are not the ones this machine booted from, or None. A container has its own, tidy package database: checking it would report a whole host as normal."""
        if self.disk.root: return None if self.disk.isfile("/etc/passwd") else "서버의 디스크로 보이지 않음(/etc/passwd가 없음)"
        if not os.path.isdir("/run/systemd/system"): return "이 파일 시스템에서 systemd가 돌고 있지 않음. 컨테이너 안이라면 호스트를 본 것이 아님"
        if any(os.path.lexists(p) for p in ("/.dockerenv", "/run/.containerenv")): return "호스트가 아니라 컨테이너 안에서 실행됨"
        try: a, b = os.stat("/"), os.stat("/proc/1/root/")
        except OSError as e: return f"호스트인지 컨테이너인지 비교하지 못함({e.strerror})" if os.geteuid() == 0 else None      # another user may never compare, and gets unreadable places reported anyway
        return None if (a.st_dev, a.st_ino) == (b.st_dev, b.st_ino) else "호스트가 아니라 컨테이너 안에서 실행됨"

    def run(self):
        why = self.wrong_place()
        if why: self.items.append({"name": self.disk.root or "/", "kind": "점검 위치", "starts": "모름", "settings": [{"path": self.disk.root or "/", "origin": UNK, "note": why, "modified": ""}], "runs": []}); return self.items
        self.units(SYSTEM, "시스템"); self.units(USER, "모든 사용자")
        homes = {}
        try: rows = [l.split(":") for l in self.disk.read("/etc/passwd").decode("utf-8", "replace").splitlines()]
        except OSError as e: rows = []; self.unreadable("사용자", "/etc/passwd", e)
        if not self.disk.root: rows += [[p.pw_name, "", "", "", "", p.pw_dir, ""] for p in pwd.getpwall()]
        for r in rows:
            if len(r) == 7 and r[5].startswith("/") and r[5] != "/": homes.setdefault(r[5].rstrip("/"), r[0])
        for n in self.ls("사용자", "/home"): homes.setdefault(f"/home/{n}", n)
        lingering = set(self.ls("사용자", "/var/lib/systemd/linger"))
        for home, name in sorted(homes.items()): self.units([f"{home}/{d}" for d in HOME], f"사용자 {name}", home, name in lingering)
        for u in self.ls("사용자", "/run/user"): self.units([f"/run/user/{u}/systemd/{d}" for d in ("user.control", "transient", "user", "generator")], f"사용자 uid {u}", homes.get(u))
        for p, col, skip in (("/etc/crontab", 1, 5), ("/etc/anacrontab", 0, 3)):
            if self.sure(p, "cron"): self.cron(p, col, skip)
        for n in self.ls("cron", "/etc/cron.d"): self.cron(f"/etc/cron.d/{n}", 1)
        for d in ("/var/spool/cron", "/var/spool/cron/crontabs"):
            for n in self.ls("cron", d):
                if n != "crontabs": self.cron(f"{d}/{n}", 0)
        for d in ("hourly", "daily", "weekly", "monthly"):
            for n in self.ls("cron", f"/etc/cron.{d}"): self.script("cron", f"/etc/cron.{d}/{n}", f"cron.{d}")
        for n in self.ls("at", "/var/spool/at"):
            if n not in (".SEQ", "spool"): self.script("at", f"/var/spool/at/{n}", "정해진 때 한 번")
        for p in ("/etc/rc.d/rc.local", "/etc/rc.local"):
            if self.sure(p, "rc.local"): self.script("rc.local", p, "부팅 때(실행 권한이 있으면)"); break
        for d in ("/var/lib/cloud/scripts/per-boot", "/var/lib/cloud/instance/boothooks"):
            for n in self.ls("cloud-init", d): self.script("cloud-init", f"{d}/{n}", "부팅 때")
        for base in ("/run/systemd", "/etc/systemd", "/usr/local/lib/systemd", "/usr/lib/systemd"):
            for g in ("system-generators", "user-generators", "system-environment-generators", "user-environment-generators"):
                for n in self.ls("generator", f"{base}/{g}"): self.script("generator", f"{base}/{g}/{n}", "부팅 때" if g[0] == "s" else "로그인할 때")
        return self.items

    def sure(self, path, kind):
        try: return self.disk.exists(path)
        except OSError as e: self.unreadable(kind, path, e); return False


def classes(item): return {f["origin"] for f in item["settings"] + item["runs"]}
def summary(items): return {"전체": len(items), PKG: sum(classes(i) <= {PKG} for i in items), **{c: sum(c in classes(i) for i in items) for c in (OUT, MOD, UNK)}}
def status(items): s = summary(items); return 10 if s[OUT] or s[MOD] else 30 if s[UNK] or not items else 0


def show(s):
    """Names come from the inspected server: control characters, line breaks and text-direction marks are printed as escapes, not obeyed."""
    return "".join(c if c.isprintable() else c.encode("unicode_escape", "surrogatepass").decode() for c in s)


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--root", default="/", help="mounted copy of another server's disk"); a.add_argument("--all", action="store_true", help="also list items that are fully package-owned"); a.add_argument("--json", action="store_true")
    o = a.parse_args(); c = Check(o.root); items = c.run(); s = summary(items)
    if o.json: print(json.dumps({"summary": s, "items": [i for i in items if o.all or not classes(i) <= {PKG}]})); return status(items)
    # The totals come first: Run Command cuts long output at the end.
    print(f"자동 실행 항목 {s['전체']}개 · 모두 패키지 소속 {s[PKG]} · 패키지 밖 {s[OUT]} · 내용이 바뀜 {s[MOD]} · 확인 불가 {s[UNK]}\n한 항목이 여러 칸에 들어갈 수 있습니다. '패키지 밖'은 악성이라는 뜻이 아니라 누가 넣었는지 물어볼 목록입니다.\n")
    if os.geteuid(): print("주의: root가 아니라서 읽지 못하는 곳이 있습니다. 그런 곳은 '확인 불가'입니다.\n")
    for i in sorted(items, key=lambda i: (min([UNK, MOD, OUT, PKG].index(x) for x in classes(i) or {PKG}), i["kind"], i["name"])):
        if classes(i) <= {PKG} and not o.all: continue
        print(show(f"{i['name']}  [{i['kind']}, {i['starts']}]"))
        for label, fs in (("설정", i["settings"]), ("실행", i["runs"])):
            for f in fs: print(show(f"  {label}  {f['origin']:<6}  {f['path']}" + (f"  {f['modified']}" if f["modified"] and f["origin"] != PKG else "") + (f"  ({f['note']})" if f["note"] else "")))
    return status(items)


if __name__ == "__main__": sys.exit(main())
