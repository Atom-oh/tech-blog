"""check-autostart.py: an unreadable or unresolved thing must never be reported as normal, and "outside a package" must never be called malicious.
A fake `rpm` and a small directory tree stand in for a server. Nothing on this machine is inspected."""
import hashlib, json, os, subprocess, sys, tempfile, time, unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "assets/data/unpackaged-autostart-services/scripts/check-autostart.py"
PKG, OUT, MOD, UNK = "패키지 소속", "패키지 밖", "내용이 바뀜", "확인 불가"
UNIT = "[Service]\nExecStart={}\n[Install]\nWantedBy=multi-user.target\n"


class CheckAutostart(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name, "disk"); self.bin = Path(self.tmp.name, "bin"); self.bin.mkdir(); self.rows = [f"filler\t/usr/share/f{i}\t\t\t0" for i in range(200)]
        (self.root / "usr/lib/systemd/system").mkdir(parents=True); (self.root / "lib").symlink_to("usr/lib"); (self.root / "bin").symlink_to("usr/bin")
        self.owned("/usr/bin/bash", "bash\n"); self.owned("/usr/bin/tool", "tool\n"); self.put("/etc/passwd", "root:x:0:0::/root:/bin/bash\nann:x:1000:1000::/home/ann:/bin/bash\n")

    def put(self, path, text):
        p = self.root / path.lstrip("/"); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text); return p
    def owned(self, path, text, record=None, flags=0):
        self.put(path, text); self.rows.append(f"pkg\t{record or path}\t{hashlib.sha256(text.encode()).hexdigest()}\t\t{flags}")
    def link(self, path, target):
        p = self.root / path.lstrip("/"); p.parent.mkdir(parents=True, exist_ok=True); p.symlink_to(target)

    def check(self, rpm=None, *args):
        (self.bin / "rows").write_text("\n".join(self.rows) + "\n"); f = self.bin / "rpm"; f.write_text("#!/bin/sh\n" + (rpm or f"cat {self.bin}/rows") + "\n"); f.chmod(0o755)
        r = subprocess.run([sys.executable, "-I", str(SCRIPT), "--root", str(self.root), "--json", "--all", *args], env={**os.environ, "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}"}, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.stderr, ""); j = json.loads(r.stdout); self.code = r.returncode; self.summary = j["summary"]; return {i["name"]: i for i in j["items"]}
    def origins(self, item, part): return {f["path"]: f["origin"] for f in item[part]}

    def test_package_unit_is_owned_even_when_recorded_under_the_old_lib_path(self):
        self.owned("/usr/lib/systemd/system/a.service", UNIT.format("/bin/tool"), record="/lib/systemd/system/a.service"); i = self.check()["a.service"]
        self.assertEqual(self.origins(i, "settings"), {"/usr/lib/systemd/system/a.service": PKG}); self.assertEqual(self.origins(i, "runs"), {"/bin/tool": PKG}); self.assertEqual(self.code, 0)

    def test_added_unit_and_program(self):
        self.put("/etc/systemd/system/system-update.service", UNIT.format("-/usr/local/bin/system-update")); self.put("/usr/local/bin/system-update", "x"); self.link("/etc/systemd/system/multi-user.target.wants/system-update.service", "/etc/systemd/system/system-update.service")
        i = self.check()["system-update.service"]; self.assertEqual((self.origins(i, "settings"), self.origins(i, "runs"), i["starts"], self.code), ({"/etc/systemd/system/system-update.service": OUT}, {"/usr/local/bin/system-update": OUT}, "부팅 때", 10))

    def test_changed_unit_and_changed_program(self):
        self.owned("/usr/lib/systemd/system/a.service", UNIT.format("/usr/bin/tool")); self.put("/usr/bin/tool", "changed"); self.owned("/usr/lib/systemd/system/b.service", UNIT.format("/usr/bin/bash")); self.put("/usr/lib/systemd/system/b.service", UNIT.format("/usr/bin/bash") + "#")
        i = self.check(); self.assertEqual(self.origins(i["a.service"], "settings"), {"/usr/lib/systemd/system/a.service": PKG}); self.assertEqual(self.origins(i["a.service"], "runs"), {"/usr/bin/tool": MOD}); self.assertEqual(i["b.service"]["settings"][0]["origin"], MOD)

    def test_drop_in_on_a_package_unit(self):
        self.owned("/usr/lib/systemd/system/a.service", UNIT.format("/usr/bin/tool")); self.put("/etc/systemd/system/a.service.d/x.conf", "[Service]\nExecStartPost=/opt/x\n"); self.put("/opt/x", "x"); i = self.check()["a.service"]
        self.assertEqual(self.origins(i, "settings"), {"/usr/lib/systemd/system/a.service": PKG, "/etc/systemd/system/a.service.d/x.conf": OUT}); self.assertEqual(self.origins(i, "runs"), {"/usr/bin/tool": PKG, "/opt/x": OUT})

    def test_copy_in_etc_replaces_the_package_unit(self):
        self.owned("/usr/lib/systemd/system/a.service", UNIT.format("/usr/bin/tool")); self.put("/etc/systemd/system/a.service", UNIT.format("/usr/bin/tool")); i = self.check()["a.service"]
        self.assertEqual(i["settings"][0]["origin"], OUT); self.assertIn("대신 쓰임", i["settings"][0]["note"])

    def test_interpreter_arguments_are_followed(self):
        self.put("/opt/x.sh", "x"); self.put("/etc/systemd/system/a.service", UNIT.format("/bin/bash /opt/x.sh")); self.put("/etc/systemd/system/b.service", UNIT.format("/bin/bash -c 'sleep 1; exec /opt/x.sh --now'")); i = self.check()
        for n in ("a.service", "b.service"): self.assertEqual(self.origins(i[n], "runs"), {"/bin/bash": PKG, "/opt/x.sh": OUT})

    def test_shell_text_that_cannot_be_followed_is_unknown(self):
        for n, c in (("a", "/bin/bash -c 'some $THING'"), ("b", "$PROGRAM --now"), ("c", "/opt/gone"), ("d", "/bin/bash ${DIR}/x.sh")): self.put(f"/etc/systemd/system/{n}.service", UNIT.format(c))
        i = self.check()
        for n in "abcd": self.assertIn(UNK, self.origins(i[f"{n}.service"], "runs").values(), n)

    def test_comments_do_not_hide_the_line_after_them(self):
        for n in "abcde": self.put(f"/opt/{n}", n)
        self.put("/etc/systemd/system/a.service", "[Service]\n# note \\\nExecStart=/opt/a\n"); self.put("/etc/systemd/system/b.service", "[Service]\n; note \\\nExecStart=/opt/b\n")
        self.put("/etc/systemd/system/c.service", "[Service]\nExecStart=/bin/bash \\\n# note\n  ; note \\\n  /opt/c\nExecStop=/opt/d\n"); self.put("/etc/systemd/system/e.service", "[Service]\nDescription=x\\\\\nExecStart=/opt/e\n"); i = self.check()
        for n, want in (("a", ["/opt/a"]), ("b", ["/opt/b"]), ("c", ["/bin/bash", "/opt/c", "/opt/d"]), ("e", ["/opt/e"])): self.assertEqual(sorted(self.origins(i[f"{n}.service"], "runs")), want)

    def test_a_file_full_of_continuations_does_not_stall_the_report(self):
        self.put("/etc/systemd/system/a.service", "[Service]\nExecStart=/opt/a \\\n" + "\\\n" * 520000 + "\nExecStop=/opt/b\n"); self.put("/opt/a", "a"); self.put("/opt/b", "b"); t = time.monotonic(); i = self.check()
        self.assertEqual(sorted(self.origins(i["a.service"], "runs")), ["/opt/a", "/opt/b"]); self.assertLess(time.monotonic() - t, 20)

    def test_an_endless_command_is_unknown_and_does_not_stall_the_report(self):
        self.put("/etc/systemd/system/a.service", UNIT.format("/bin/bash " + "$" * 900000)); self.put("/etc/systemd/system/b.service", UNIT.format("/bin/bash " + "$" * 16000)); t = time.monotonic(); i = self.check()
        for n in "ab": self.assertIn(UNK, self.origins(i[f"{n}.service"], "runs").values(), n)
        self.assertLess(time.monotonic() - t, 20)

    def test_line_ends_and_repeated_trigger_targets_follow_systemd(self):
        for k, eol in enumerate(("\r\n", "\n\r", "\r", "\0", "\n\r\0")): self.put(f"/etc/systemd/system/e{k}.service", ""); (self.root / f"etc/systemd/system/e{k}.service").write_bytes(f"[Service]{eol}ExecStart=\\{eol}/opt/e{eol}".encode())
        self.put("/opt/e", "e")
        for k, key in (("timer", "Unit"), ("socket", "Service")):
            for n in ("one", "two"): self.put(f"/etc/systemd/system/{k}-{n}.service", UNIT.format("/opt/e"))
            self.put(f"/etc/systemd/system/x.{k}", f"[{k.title()}]\n{key}={k}-one.service\n{key}={k}-two.service\n"); self.link(f"/etc/systemd/system/{k}s.target.wants/x.{k}", f"/etc/systemd/system/x.{k}")
        i = self.check()
        for k in range(5): self.assertEqual(self.origins(i[f"e{k}.service"], "runs"), {"/opt/e": OUT}, k)
        self.assertEqual((i["timer-one.service"]["starts"], i["socket-two.service"]["starts"]), ("x.timer가 부름", "x.socket가 부름"))

    def test_running_containers_are_not_listed_as_starting_at_boot(self):
        self.put("/run/systemd/transient/docker-abc.scope", "[Scope]\n"); self.put("/run/systemd/transient/docker-abc.scope.d/50-x.conf", "[Scope]\nMemoryMax=1G\n"); self.put("/etc/systemd/system/init.scope.d/x.conf", "[Unit]\nWants=x.service\n"); i = self.check()
        self.assertNotIn("docker-abc.scope", i); self.assertEqual(i["init.scope"]["settings"][0]["origin"], OUT)

    def test_a_long_home_folder_cannot_make_a_command_endless(self):
        home = "/home/" + "/".join(["h" * 200] * 15); self.put("/etc/passwd", f"root:x:0:0::/root:/bin/bash\no:x:1001:1001::{home}:/bin/bash\n")
        for n, c in (("a", "%h" * 8000), ("b", "$HOME" * 3000)): self.put(f"{home}/.config/systemd/user/{n}.service", UNIT.format("/bin/bash " + c))
        t = time.monotonic(); i = self.check(); self.assertLess(time.monotonic() - t, 10)
        for n in "ab": self.assertIn("너무 길어", i[f"{n}.service"]["runs"][0]["note"])

    def test_every_generator_folder_is_listed(self):
        paths = [f"{b}/{k}-{g}/x" for b in ("/etc/systemd", "/usr/lib/systemd") for k in ("system", "user") for g in ("generators", "environment-generators")]
        for p in paths: self.put(p, "x")
        i = self.check()
        for p in paths: self.assertEqual((self.origins(i[p], "runs"), i[p]["starts"]), ({p: OUT}, "부팅 때" if "/system-" in p else "로그인할 때"))

    def test_an_odd_home_folder_does_not_stop_the_report(self):
        self.put("/etc/passwd", "root:x:0:0::/root:/bin/bash\nodd:x:1001:1001::/home/o\\1\\q:/bin/bash\nnul:x:1002:1002::/home/n\0:/bin/bash\n"); self.put("/home/o\\1\\q/.config/systemd/user/a.service", UNIT.format("%h/x ~/y $HOME/z")); self.put("/home/o\\1\\q/x", "x")
        self.put("/etc/systemd/system/b.service", UNIT.format("/bin/bash /opt/%%x")); self.put("/etc/systemd/system/z.service", UNIT.format("/opt/z")); self.put("/opt/z", "z"); i = self.check()
        self.assertIn(OUT, i["a.service"]["settings"][0]["origin"]); self.assertEqual(self.origins(i["z.service"], "runs"), {"/opt/z": OUT}); self.assertIn(UNK, self.origins(i["b.service"], "runs").values()); self.assertGreater(self.summary[UNK], 1)

    def test_user_units_and_linger(self):
        self.put("/home/ann/.config/systemd/user/u.service", UNIT.format("%h/.local/bin/u")); self.put("/home/ann/.local/bin/u", "x"); self.link("/home/ann/.config/systemd/user/default.target.wants/u.service", "../u.service")
        i = self.check()["u.service"]; self.assertEqual((i["starts"], self.origins(i, "runs")), ("로그인할 때", {"/home/ann/.local/bin/u": OUT}))
        self.put("/var/lib/systemd/linger/ann", ""); self.assertEqual(self.check()["u.service"]["starts"], "부팅 때(linger)")

    def test_timer_cron_rc_local_and_cloud_init(self):
        self.put("/etc/systemd/system/t.timer", "[Timer]\nOnBootSec=1\n"); self.link("/etc/systemd/system/timers.target.wants/t.timer", "../t.timer"); self.put("/etc/systemd/system/t.service", "[Service]\nExecStart=/opt/x\n"); self.put("/opt/x", "x")
        self.put("/etc/cron.d/j", "MAILTO=root\n*/2 * * * * root /opt/x\n@reboot root cd / && /opt/x\n"); self.put("/etc/rc.d/rc.local", "x"); self.put("/var/lib/cloud/scripts/per-boot/b.sh", "x"); i = self.check()
        self.assertEqual(i["t.service"]["starts"], "t.timer가 부름"); self.assertEqual(self.origins(i["/etc/cron.d/j"], "runs")["/opt/x"], OUT)
        for n in ("/etc/rc.d/rc.local", "/var/lib/cloud/scripts/per-boot/b.sh"): self.assertEqual(i[n]["runs"][0]["origin"], OUT)

    def test_broken_package_database_is_unknown_not_outside(self):
        self.owned("/usr/lib/systemd/system/a.service", UNIT.format("/usr/bin/tool"))
        for rpm in ("exit 1", "true", "echo 'pkg\t/usr/bin/tool\t\t\t0'", "echo garbage"):
            i = self.check(rpm)["a.service"]; self.assertEqual({f["origin"] for f in i["settings"] + i["runs"]}, {UNK}, rpm); self.assertEqual(self.code, 30)

    def test_owned_file_without_a_recorded_digest_is_unknown(self):
        self.put("/usr/lib/systemd/system/a.service", UNIT.format("/usr/bin/tool")); self.rows.append("pkg\t/usr/lib/systemd/system/a.service\t\t\t64"); self.assertEqual(self.check()["a.service"]["settings"][0]["origin"], UNK)

    @unittest.skipIf(os.geteuid() == 0, "root can read everything")
    def test_unreadable_places_are_unknown(self):
        self.put("/home/ann/.config/systemd/user/u.service", UNIT.format("/opt/x")); (self.root / "home/ann").chmod(0); self.addCleanup((self.root / "home/ann").chmod, 0o755)
        self.owned("/usr/lib/systemd/system/a.service", UNIT.format("/usr/bin/tool")); (self.root / "usr/bin/tool").chmod(0); i = self.check()
        self.assertTrue(any(n.startswith("/home/ann/") and v["settings"][0]["origin"] == UNK for n, v in i.items()), i.keys()); self.assertEqual(i["a.service"]["runs"][0]["origin"], UNK); self.assertEqual(self.code, 30)

    def test_links_stay_inside_the_inspected_disk(self):
        self.link("/etc/systemd/system/a.service", "/opt/a.service"); self.put("/opt/a.service", UNIT.format("/usr/bin/tool")); self.link("/etc/systemd/system/m.service", "/dev/null"); i = self.check()
        self.assertEqual(i["a.service"]["settings"][0]["origin"], OUT); self.assertNotIn("m.service", i)

    def test_hostile_names_and_files_cannot_hang_crash_or_repaint_the_report(self):
        d = self.root / "etc/systemd/system"; d.mkdir(parents=True); os.mkfifo(d / "pipe.service"); self.put("/etc/systemd/system/big.service", "#" * (1 << 21)); self.put("/etc/systemd/system/lines.service", "\n" * ((1 << 20) - 1)); self.put("/etc/systemd/system/ok.service", UNIT.format("/opt/x")); self.put("/opt/x", "x")
        self.put("/etc/systemd/system/\x1b[2Jz\u202e.service", UNIT.format("/opt/x")); Path(os.fsdecode(os.fsencode(d) + b"/bad\xff.service")).write_text(UNIT.format("/opt/x")); i = self.check()
        self.assertEqual({f["origin"] for f in i["pipe.service"]["settings"]}, {UNK}); self.assertIn(UNK, {f["origin"] for f in i["big.service"]["settings"]}); self.assertIn("ok.service", i)
        r = subprocess.run([sys.executable, "-I", str(SCRIPT), "--root", str(self.root)], env={**os.environ, "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}"}, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 10, r.stderr); self.assertNotIn("\x1b", r.stdout); self.assertNotIn("\u202e", r.stdout); self.assertIn("\\x1b[2Jz\\u202e.service", r.stdout); self.assertIn("bad\\udcff.service", r.stdout)

    def test_a_container_or_an_empty_mount_is_not_reported_as_a_normal_server(self):
        code = "import importlib.util,json,os,sys;s=importlib.util.spec_from_file_location('c',sys.argv[1]);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);m.os.path.isdir=lambda p:False;c=m.Check('/');i=c.run();print(json.dumps([m.status(i),m.summary(i)]))"
        r = subprocess.run([sys.executable, "-B", "-c", code, str(SCRIPT)], capture_output=True, text=True, timeout=60); code, s = json.loads(r.stdout); self.assertEqual((code, s[UNK], s[PKG]), (30, 1, 0))
        (self.root / "etc/passwd").unlink(); i = self.check(); self.assertEqual((self.code, self.summary[UNK], len(i)), (30, 1, 1))

    def test_root_that_cannot_compare_with_pid_1_gets_unknown(self):
        code = """import importlib.util,json,os,sys
s=importlib.util.spec_from_file_location('c',sys.argv[1]);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);real=os.stat
def stat(p,*a,**k):
    if p=='/proc/1/root/': raise PermissionError(13,'Permission denied')
    return real(p,*a,**k)
os.stat=stat;os.path.isdir=lambda p:True;os.path.lexists=lambda p:p==sys.argv[2];out=[]
for uid in (0,1000): os.geteuid=lambda:uid;out.append(m.Check('/').wrong_place())
print(json.dumps(out))"""
        run = lambda marker: json.loads(subprocess.run([sys.executable, "-B", "-c", code, str(SCRIPT), marker], capture_output=True, text=True, timeout=60).stdout)
        root, other = run("none"); self.assertIn("비교하지 못함", root); self.assertIsNone(other)
        self.assertTrue(all("컨테이너 안" in w for w in run("/.dockerenv")))

    def test_text_output_never_says_malicious_and_nothing_is_written(self):
        self.put("/etc/systemd/system/a.service", UNIT.format("/opt/x")); self.check(); before = sorted((str(p), p.lstat().st_mtime_ns) for p in self.root.rglob("*"))
        r = subprocess.run([sys.executable, "-I", str(SCRIPT), "--root", str(self.root)], env={**os.environ, "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}"}, capture_output=True, text=True, timeout=60)
        self.assertIn("악성이라는 뜻이 아니라", r.stdout); self.assertNotIn("위험", r.stdout); self.assertEqual(before, sorted((str(p), p.lstat().st_mtime_ns) for p in self.root.rglob("*")))


if __name__ == "__main__":
    unittest.main()
