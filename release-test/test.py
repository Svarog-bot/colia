#!/usr/bin/env python3
"""A published release of Colia, tested from its .dmg on a clean Mac: install, first start, first task, removal, upgrade.

    python3 test.py --new v0.1.0-preview.2 --old v0.1.0-preview.1 OUT     on a Mac GitHub lends (release-test-mac.yml)
    python3 test.py --new … --here OUT                                    only what installs and starts nothing

It installs, starts and removes Colia for real, so it refuses any Mac but GitHub's own; `--here` stops after the package.
It works as a person does: the window is read and pressed through accessibility (probe.swift), the agent is a stand-in
(`claude` beside this), the project is made up. The parts stand on their own, so a fault in one does not hide another:

- **package**: the files of both chips against the sums the release publishes, the image, the seal, the parts and their
  chip; then the same check on three copies broken on purpose, which has to stop at the right step;
- **first**: macOS's word on the download (an unsigned app is stopped, a signed one asked about once), the first start without Claude Code, then with it: the project Colia finds, Set up, the first task until it
  waits for the person, the phone page;
- **removal**: `colia uninstall`: what it promises to remove is gone, the work stays;
- **upgrade**: the older release with a project, two tasks and a talk, the newer over it, and all of it is still there;
- **folder**: “Choose a Folder…” on the first start. Where macOS's folder window opens for no program, not run.

OUT gets report.md, log.txt and a picture of each step. The report's first line says which chip really ran. Exit 0 green,
1 red. A job that got no Mac never comes here: release-test.yml says "not run". Standard library only, Python 3.9."""

import argparse
import concurrent.futures
import hashlib
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

# What a green run does not cover, said in every report.
NOT_COVERED = (
    "“New Project…” on the first start: in 0.1.0-preview.2 it says “Colia isn't running — start it, then try again”. The "
    "test takes the project Colia finds and says nothing about that button until it is mended.",
    "The first task's field takes a click first: in 0.1.0-preview.2 the cursor stands in a second, lower field.",
    "A Mac without Apple's developer tools, where Colia's first screen says “git is missing”: GitHub's Macs have them. By hand.",
    "The window's own preferences: only Remove Colia in the window takes them away, `colia uninstall` leaves them. By hand.",
    "“Open Anyway” in System Settings, the browser's own download and macOS's permission questions: checked by hand.",
)
SOURCE = os.path.dirname(os.path.abspath(__file__))
RELEASES = "https://github.com/coliahq/colia/releases"
HOME = os.path.expanduser("~")
APP = "/Applications/Colia.app"
MACOS = APP + "/Contents/MacOS/"
AGENT = HOME + "/Library/LaunchAgents/dev.colia.coliad.plist"
SHOP = HOME + "/shop"
CHIPS = {"arm64": "Apple silicon", "x86_64": "Intel"}
CHIPS_OF = {"arm64": {"arm64"}, "universal": {"arm64", "x86_64"}}
PARTS = ("ColiaApp", "colia", "coliad")


class Red(Exception):
    """A step that did not come out, in words for the report."""


class RedGoesOn(Red):
    """Red, but the test has mended it by hand, so the steps after it still say something."""


class NotReached(Exception):
    """What this step looks at never came about, for a reason another red step names."""


def alone(step):
    """The steps after this one do not need it: when it is red, they are still tried."""
    step.alone = True
    return step


class NoFolderWindow(Red):
    """macOS's own folder window did not come."""


class NotRun(Exception):
    """A step this Mac itself cannot do: neither green nor red, and the report's first line names it."""


class Test:
    def __init__(self, args):
        self.args = args
        self.out = os.path.abspath(args.out)
        os.makedirs(self.out, exist_ok=True)
        self.work = tempfile.mkdtemp(prefix="colia-release-")
        self.chip = subprocess.run(["uname", "-m"], stdout=subprocess.PIPE, universal_newlines=True).stdout.strip()
        self.started = time.time()
        self.rows, self.red, self.not_run = [], [], []
        self.asides = []  # what is green, but whoever reads only the first line has to know
        self.shots, self.opened = 0, False
        self.probe_path = os.path.join(self.work, "probe")
        self.images = {}
        open(os.path.join(self.out, "log.txt"), "w").close()

    # What the steps are made of.

    def log(self, text):
        line = f"[{time.time() - self.started:5.0f}] {text}"
        print(line, flush=True)
        with open(os.path.join(self.out, "log.txt"), "a", encoding="utf-8") as f:
            f.write(line + "\n")

    def run(self, *words, limit=60, ok=True, quiet=False, cwd=None, env=None):
        """The command's output; with `ok` a failure is red."""
        try:
            done = subprocess.run(words, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  universal_newlines=True, errors="replace", timeout=limit, cwd=cwd,
                                  env=env)
            code, said = done.returncode, done.stdout
        except subprocess.TimeoutExpired:
            code, said = -1, f"no end in {limit} s"
        except OSError as e:  # the program is not there, as after a removal
            code, said = 127, str(e)
        shown = " ".join(words).replace(self.work, "…")
        if not quiet:
            most = 20000 if "tree" in words else 3000  # what the window holds is what a red step is understood by
            self.log(f"$ {shown} → {code}\n{said.strip()[:most]}")
        if ok and code:
            raise Red(f"`{shown[:120]}` failed: {said.strip()[-300:]}")
        return said

    def colia(self, *words, **more):
        """As from the person's Terminal, whose PATH has Claude Code: `daemon install` keeps that PATH for the agents."""
        env = dict(os.environ, PATH=HOME + "/.local/bin:" + os.environ["PATH"])
        return self.run(MACOS + "colia", *words, env=env, **more)

    def probe(self, *words, **more):
        return self.run(self.probe_path, *words, **more)

    def until(self, what, look, limit=60, every=1.0):
        end = time.time() + limit
        while True:
            got = look()
            if got:
                return got
            if time.time() > end:
                raise Red(f"{what}: not in {limit} s")
            time.sleep(every)

    def picture(self, name):
        if self.args.here:
            return
        self.shots += 1
        path = os.path.join(self.out, f"{self.shots:02d}-{name}.png")
        self.run("screencapture", "-x", path, limit=30, ok=False, quiet=True)
        if not os.path.exists(path):
            raise Red(f"no picture of “{name}”: screencapture wrote nothing")
        self.log(f"picture: {os.path.basename(path)}")

    def part(self, name, *steps):
        """The steps one after another. A red one ends this part, not the test, and the rest are named as not reached; unless
        the rest can do without it."""
        for at, step in enumerate(steps, 1):
            about, begun = step.__doc__.strip(), time.time()
            self.log(f"== {name}: {about}")
            try:
                more = step() or ""
                self.rows.append(("green", name, about, more, time.time() - begun))
            except NotReached as e:
                self.unreached(name, str(e), step)
            except NotRun as e:
                self.log(f"not run: {e}")
                self.rows.append(("not run", name, about, str(e), time.time() - begun))
                self.not_run.append(about)
                return self.unreached(name, "the step before it was not run", *steps[at:])
            except Exception as e:  # a fault of the test itself is red too, and says so
                why = str(e) if isinstance(e, Red) else f"the test itself failed: {type(e).__name__}: {e}"
                self.log(f"RED: {why}")
                self.rows.append(("RED", name, about, why, time.time() - begun))
                self.red.append(f"{name}: {about}")
                if not self.args.here:
                    self.look_closer()
                if not isinstance(e, RedGoesOn) and not getattr(step, "alone", False):
                    return self.unreached(name, "the step before it was red", *steps[at:])

    def unreached(self, name, why, *steps):
        for step in steps:
            self.rows.append(("not reached", name, step.__doc__.strip(), why, 0))

    def look_at_the_agent(self):
        """What the agent and Colia think of each other, for whoever reads a red test."""
        self.run("tail", "-40", HOME + "/stand-in.log", ok=False)
        self.run("sh", "-c", f"'{MACOS}colia' events | tail -15", ok=False, cwd=SHOP)
        self.colia("ls", ok=False, cwd=SHOP)
        for pid in self.run("pgrep", "-f", ".local/bin/claude", ok=False, quiet=True).split():
            self.run("ps", "-o", "pid,ppid,stat,etime,command", "-g", pid, ok=False)
            self.run("sh", "-c", f"sample {pid} 1 2>/dev/null | grep -A45 'Call graph'", ok=False)

    def look_closer(self):
        try:
            self.picture("red")
        except Red as e:
            self.log(str(e))
        if self.pid():
            self.probe("tree", self.pid(), ok=False)
        self.run("tail", "-40", HOME + "/.colia/launchd.err.log", ok=False)
        if os.path.exists(HOME + "/stand-in.log"):
            self.look_at_the_agent()

    # The package.

    def download(self):
        """The files are the ones whose sums the release publishes"""
        wanted = []
        for tag in [self.args.new] + ([] if self.args.here or not self.args.old else [self.args.old]):
            files = self.files_of(tag)
            for kind, (name, published) in files.items():
                if tag == self.args.new or kind == self.kind(files):
                    wanted.append((tag, kind, os.path.join(self.work, name), f"{RELEASES}/download/{tag}/{name}", published))
        with concurrent.futures.ThreadPoolExecutor() as side_by_side:
            for done in [side_by_side.submit(self.run, "curl", "-fsSL", "--retry", "3", "-o", path, url, limit=400)
                         for _, _, path, url, _ in wanted]:
                done.result()
        for tag, kind, path, _, published in wanted:
            self.sum_is(path, published)
            self.images.setdefault(tag, {})[kind] = path
        return ", ".join(os.path.basename(path) for _, _, path, _, _ in wanted)

    def files_of(self, tag):
        """A release's disk images and their published sums. A preview has one for Apple silicon and one for both chips, with
        the sums on its page; `make release` makes a single one for both chips, with its sum in a file beside it."""
        with urllib.request.urlopen(f"{RELEASES}/tag/{tag}", timeout=60) as page:
            text = page.read().decode()
        # A candidate (v1.0.0-rc.1) carries the very file that goes out later as v1.0.0, so under that name too.
        own = tag[1:] if tag.startswith("v") else tag
        names = [(kind, f"Colia-{version}{end}.dmg") for version in dict.fromkeys((own, re.sub(r"-rc\.\d+$", "", own)))
                 for kind, end in (("arm64", "-arm64"), ("universal", "-universal"), ("universal", ""))]
        found = {}
        for kind, name in names:
            said = re.search(r"\b([0-9a-f]{64})\s+" + re.escape(name), text)
            if not said:
                beside = self.run("curl", "-fsSL", "--retry", "2", f"{RELEASES}/download/{tag}/{name}.sha256", ok=False, quiet=True)
                said = re.match(r"([0-9a-f]{64})\b", beside)
            if said:
                found.setdefault(kind, (name, said.group(1)))
        if "universal" not in found:
            raise Red(f"{tag} publishes no sum for a disk image that runs on both chips")
        return found

    def kind(self, files):
        """The file a person with this Mac takes."""
        return "arm64" if self.chip == "arm64" and "arm64" in files else "universal"

    def sum_is(self, path, published):
        with open(path, "rb") as f:
            got = hashlib.sha256(f.read()).hexdigest()
        if got != published:
            raise Red(f"the sum of {os.path.basename(path)} is {got}, published is {published}")

    def mounted(self, image, use):
        place = tempfile.mkdtemp(prefix="image-", dir=self.work)
        self.run("hdiutil", "attach", "-readonly", "-nobrowse", "-noautoopen", "-mountpoint", place, image, limit=180,
                 quiet=True)
        try:
            return use(place)
        finally:
            self.run("hdiutil", "detach", place, "-force", ok=False, quiet=True)

    def whole(self, image, chips):
        """Everything that can be said of a package without starting it."""
        def look(place):
            app = place + "/Colia.app"
            if not os.path.isdir(app):
                raise Red("Colia.app is not in the image")
            if not os.path.islink(place + "/Applications") or os.readlink(place + "/Applications") != "/Applications":
                raise Red("the image has no way to Applications")
            for name in PARTS:
                part = f"{app}/Contents/MacOS/{name}"
                if not os.access(part, os.X_OK):
                    raise Red(f"{name} is missing from the app")
                got = set(self.run("lipo", "-archs", part, quiet=True).split())
                if got != chips:
                    raise Red(f"{name} is built for {sorted(got)}, not {sorted(chips)}")
            self.run("codesign", "--verify", "--deep", "--strict", app, limit=180, quiet=True)
            with open(app + "/Contents/Info.plist", "rb") as f:
                return plistlib.load(f)
        return self.mounted(image, look)

    def packages(self):
        """Every file opens, is whole, matches its seal and is built for its chips"""
        said = {(info["ColiaCommit"], info["ColiaVersion"]) for info in (
            self.whole(path, CHIPS_OF[kind]) for kind, path in self.images[self.args.new].items())}
        if len(said) > 1:
            raise Red(f"the files hold different builds: {sorted(said)}")
        (self.commit, version), = said
        return f"Colia {version}"

    def broken(self):
        """A package broken on purpose is refused, each at its own step"""
        kind = "arm64" if "arm64" in self.images[self.args.new] else "universal"
        good, bad = self.images[self.args.new][kind], os.path.join(self.work, "bad.dmg")
        with open(good, "rb") as f:
            published = hashlib.sha256(f.read()).hexdigest()
        shutil.copyfile(good, bad)
        with open(bad, "r+b") as f:
            f.seek(1000000)
            f.write(b"broken")
        self.refused(lambda: self.sum_is(bad, published), "the sum of")

        folder = os.path.join(self.work, "bad")
        os.mkdir(folder)
        self.mounted(good, lambda place: self.run("ditto", place + "/Colia.app", folder + "/Colia.app", quiet=True))
        os.symlink("/Applications", folder + "/Applications")
        for harm, words in ((lambda: open(folder + "/Colia.app/Contents/Resources/added", "w").close(), "codesign"),
                            (lambda: os.remove(folder + "/Colia.app/Contents/MacOS/coliad"), "coliad is missing")):
            harm()
            self.run("hdiutil", "create", "-quiet", "-ov", "-srcfolder", folder, "-volname", "Broken", bad, limit=180)
            self.refused(lambda: self.whole(bad, CHIPS_OF[kind]), words)
        return "a changed byte, an added file, a missing part"

    def refused(self, check, words):
        try:
            check()
        except Red as e:
            if words not in str(e):
                raise Red(f"the broken package was refused for another reason: {e}") from e
            self.log(f"refused as it should be: {e}")
            return
        raise Red(f"a broken package passed; it should have stopped at “{words}”")

    # The window.

    def pid(self):
        """The window's process; the helper is the same program with `--daemon`."""
        for line in self.run("ps", "-axo", "pid=,args=", quiet=True).splitlines():
            number, _, args = line.strip().partition(" ")
            if args.strip().startswith(MACOS + "ColiaApp") and "--daemon" not in args:
                return number
        return None

    def install(self, tag, marked):
        """As a person does it: the app from the image over whatever stands in Applications."""
        if os.path.exists(APP):
            shutil.rmtree(APP)
        self.mounted(self.images[tag][self.kind(self.images[tag])],
                     lambda place: self.run("ditto", place + "/Colia.app", APP, limit=180, quiet=True))
        self.run("xattr", "-dr", "com.apple.quarantine", APP, ok=False, quiet=True)
        if marked:
            self.mark(APP)

    def mark(self, app):
        """What a browser puts on a download and curl does not. Finder leaves it as it is when it moves the app."""
        self.run("xattr", "-w", "com.apple.quarantine", f"0081;{int(time.time()):x};Safari;", app, quiet=True)

    def open_window(self):
        self.opened = True
        self.run("open", APP, limit=120)
        self.until("Colia's window", lambda: self.pid() and "layer 0" in self.probe("windows", self.pid(), quiet=True),
                   limit=90)
        time.sleep(3)

    def forget_the_window(self):
        """The window's own settings, which `uninstall` leaves: with them the first start is not a first one."""
        self.run("defaults", "delete", "dev.colia.app", ok=False)

    def quit_window(self):
        if self.pid():
            self.run("osascript", "-e", 'quit app "Colia"', limit=30, ok=False)
            try:
                self.until("the window closes", lambda: not self.pid(), limit=30)
            except Red:
                self.asides.append("once Colia did not quit when asked and was ended by force")
                self.run("pkill", "-9", "-f", MACOS + "ColiaApp$", ok=False)  # the window alone, not the helper
                time.sleep(2)

    def words(self):
        return self.probe("tree", self.pid(), ok=False, quiet=True) if self.pid() else ""

    def sees(self, words, limit=40):
        return self.until(f"“{words}” in the window", lambda: words in self.words(), limit=limit)

    def presses(self, words, limit=20):
        self.sees(words, limit)
        self.probe("press", self.pid(), words)
        time.sleep(1)

    # The first start.

    def reader(self):
        """The Mac is clean, and the program that reads the window is built"""
        self.run("xcrun", "swiftc", "-swift-version", "5", "-suppress-warnings", "-o", self.probe_path,
                 SOURCE + "/probe.swift", limit=300)
        for path in (APP, HOME + "/.colia", AGENT):
            if os.path.exists(path):
                raise Red(f"this Mac is not clean: {path} is here")

    @alone
    def gatekeeper(self):
        """macOS says of the download what it says of an app signed like this one"""
        self.install(self.args.new, marked=True)
        try:
            return self.asked_about_the_download()
        finally:  # whatever came of it, the next step is a first start, from the app's own place
            self.run("pkill", "-9", "-f", "/Colia.app/Contents/MacOS/ColiaApp", ok=False)
            self.run("xattr", "-dr", "com.apple.quarantine", APP, ok=False)
            self.forget_the_window()

    def asked_about_the_download(self):
        self.opened = True
        if "Authority=Developer ID Application" in self.run("codesign", "-dvv", APP):
            return self.opens_signed(APP, "ColiaApp")
        self.warned(APP, "ColiaApp", "Not Opened", "Done")
        # "Open Anyway" in System Settings asks for a password; the mark taken away after this step stands in for it.
        return "not signed by Apple: “Not Opened”; “Open Anyway” itself is checked by hand"

    @alone
    def signed_trial(self):
        """Trial: a signed app of this Mac, marked as a download, takes the signed road"""
        app = HOME + "/Applications/Google Chrome.app"
        os.makedirs(HOME + "/Applications", exist_ok=True)
        self.run("ditto", "/Applications/Google Chrome.app", app, limit=180)
        self.run("xattr", "-dr", "com.apple.quarantine", app, ok=False, quiet=True)
        self.mark(app)
        if "Authority=Developer ID Application" not in self.run("codesign", "-dvv", app):
            raise Red("the check for a signature does not see this one")
        try:
            return self.opens_signed(app, "Google Chrome")
        finally:
            self.run("sh", "-c", "ps -axo args= | grep 'MacOS/Google Chrome' | grep -v grep | cut -c1-200 | head -3", ok=False)
            self.run("pkill", "-f", "Google Chrome", ok=False)
            shutil.rmtree(app, ignore_errors=True)

    def opens_signed(self, app, program):
        """A signed app gets a question, once, and then opens. “Not Opened” is the fault: signed, but not notarised."""
        self.warned(app, program, "downloaded from", "Open")
        number, place = self.until("the app after Open", lambda: self.runs(app, program), limit=90)
        self.until("its window", lambda: "layer 0" in self.probe("windows", number, quiet=True), limit=90)
        self.picture("opened-after-the-question")
        self.log(f"it runs from {place}")
        self.run("kill", number)
        self.until("the app ends", lambda: not self.runs(app, program), limit=30)
        return "signed: macOS asked once whether to open a download, and Open opened it"

    def runs(self, app, program):
        """The app's process and where it runs from: macOS runs a marked app from a hidden copy, at a path of its own."""
        end = f"/{os.path.basename(app)}/Contents/MacOS/{program}"
        for line in self.run("ps", "-axo", "pid=,args=", quiet=True).splitlines():
            number, _, args = line.strip().partition(" ")
            if args.strip().startswith("/") and args.strip().endswith(end):
                return number, args.strip()
        return None

    def warned(self, app, program, words, button):
        """Opens the app, waits for macOS's own window, checks its words and presses its button."""
        first = subprocess.Popen(["open", app], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        def warning():
            agent = self.run("pgrep", "-x", "CoreServicesUIAgent", ok=False, quiet=True).split()
            if not agent or not self.probe("windows", agent[0], quiet=True).strip():
                return None
            said = self.probe("tree", agent[0], ok=False, quiet=True)  # first it is a bar, “Verifying “Colia”…”
            return agent[0] if "AXStaticText" in said and "Verifying" not in said else None
        agent = self.until("macOS's window about the download", lambda: warning() or self.runs(app, program), limit=300)
        if not isinstance(agent, str):
            raise Red("the app opened without a word from macOS, although it is marked as a download")
        time.sleep(1)
        self.picture("gatekeeper")
        said = self.probe("tree", agent)
        if words not in said:
            raise Red(f"macOS says something else than “{words}”: "
                      + " ".join(re.findall(r"AXStaticText “(.*)” [-\d]", said))[:300])
        self.probe("click", agent, button)
        self.until("macOS's window goes", lambda: not warning(), limit=20)
        first.wait(timeout=60)

    @alone
    def welcome_bare(self):
        """The first start on a Mac without Claude Code says what is missing"""
        try:
            self.open_window()
            self.sees("What I found on this Mac")
            self.sees("No Claude Code")
            self.picture("welcome-without-claude")
        finally:
            self.quit_window()

    def set_up(self):
        """With Claude Code on the Mac: Colia finds the project it was used in, and sets itself up"""
        self.person()
        deaf, note = None, ""
        try:
            note = self.through_the_welcome()
        except RedGoesOn as e:
            deaf = e
        if "shop" not in self.colia("projects"):
            raise Red("the project is not in `colia projects`")
        self.running(self.commit)
        if deaf:
            raise deaf
        return note

    def through_the_welcome(self):
        self.open_window()
        self.sees("shop")
        self.picture("welcome-with-a-project")
        self.presses("Next")
        self.sees("What I will set up")
        self.picture("what-it-sets-up")
        self.presses("Set up Colia")
        self.sees("What should I do?", limit=90)
        self.picture("set-up")
        begun = time.time()

        def connected():
            with open(HOME + "/.claude/settings.json", encoding="utf-8") as f:
                return "7717" in f.read()
        try:
            self.until("Colia's lines in Claude Code's settings", connected, limit=45, every=0.5)
        except Red:
            # In 0.1.0-preview.2 the set-up is taken up only when the person comes back from another app.
            self.run("osascript", "-e", 'tell application "Finder" to activate', limit=30, ok=False)
            time.sleep(3)
            self.run("open", APP, limit=60)
            self.until("Colia's lines in Claude Code's settings, also after another app and back", connected, limit=45)
            raise RedGoesOn("45 s after “Set up Colia” Claude Code was not connected, so Colia would not hear the first agent, "
                            "and nothing said so. It was connected only after a switch to another app and back")
        return f"Claude Code is connected {time.time() - begun:.0f} s after the first task's screen"

    def opens_the_folder_window(self):
        """The mouse, not a press: the folder window holds the app up, so a press would wait for its answer in vain. The
        screen's list of windows says when it is there, without asking the app, which is busy opening it."""
        def windows():
            # A tip or a menu is a window too; the folder window is a large one.
            return {line for line in self.probe("windows", self.pid(), quiet=True).splitlines()
                    if int(line.split("\t")[2].split("x")[1]) > 250}

        before = windows()
        self.probe("click", self.pid(), "Choose a Folder…")
        end, looked = time.time() + 60, False
        while time.time() < end:
            if windows() - before:
                time.sleep(5)  # what is inside it is drawn by a program of macOS, which comes after the window
                return
            if not looked and time.time() > end - 50:
                looked = True
                self.picture("ten-seconds-after-the-click")
                self.run("sample", self.pid(), "2", "-file", self.out + "/after-the-click.txt", limit=60, ok=False)
            time.sleep(1)
        said = self.run("log", "show", "--last", "2m", "--style", "compact", "--predicate",
                 'process == "ColiaApp" AND messageType >= 16 OR process CONTAINS "openAndSavePanel"', limit=90, ok=False)
        with open(self.out + "/what-macos-logged.txt", "w", encoding="utf-8") as f:
            f.write(said[-300000:])
        gave_up = "; macOS gave up waiting for its own helper program" if "semaphore timed out" in said else ""
        raise NoFolderWindow("“Choose a Folder…” was clicked and no folder window came in 60 s" + gave_up)

    def folder(self):
        """“Choose a Folder…” opens macOS's folder window, and the chosen folder is the project"""
        # Colia's fault, or this Mac's? A program that does nothing but open the same window tells, and its answer stands in
        # every report: “not run” is earned by it, never assumed. Whoever comes first may find a cold Mac and warm it up for
        # the other, so they take turns: Colia first in one run, the plain program in the next.
        plain_first = int(os.environ.get("GITHUB_RUN_NUMBER", "1")) % 2 == 0
        plain = self.plain_folder_window("before Colia") if plain_first else None
        why = None
        try:
            self.choose_a_folder()
        except Red as e:
            why = e
            self.picture("choose-a-folder-red")
        plain = plain or self.plain_folder_window("after Colia")
        if not why:
            return ""
        if isinstance(why, NoFolderWindow) and "no folder window in 60 s" in plain:
            raise NotRun(f"{why}; nor for a plain program on this Mac, so it is to be tried by hand")
        if isinstance(why, NoFolderWindow) and not plain_first and "opened after" in plain:
            self.choose_a_folder()  # late, not never: the Mac may have been cold, so Colia gets the same second chance
            self.asides.append("“Choose a Folder…” opened only at the second try")
            return f"only at the second try; the first: {why}"
        raise why

    def plain_folder_window(self, turn):
        self.run("osascript", "-e", 'quit app "Colia"', limit=30, ok=False)
        begun = time.time()
        said = self.probe("panel", limit=90, ok=False).strip()
        self.rows.append(("control", "folder", f"The same window from a program that does nothing else, {turn}", said, time.time() - begun))
        return said

    def choose_a_folder(self):
        self.quit_window()
        self.install(self.args.new, marked=False)
        self.colia("uninstall", "--yes", "--data", limit=120)
        self.forget_the_window()
        shutil.rmtree(HOME + "/.claude/projects", ignore_errors=True)  # else Colia offers the project by itself
        self.open_window()
        self.sees("Choose a Folder…")
        self.opens_the_folder_window()
        folder_window = "AXWindow “Open”"
        self.sees(folder_window, limit=60)
        self.picture("the-folder-window")
        def windows():
            return len(self.probe("windows", self.pid(), quiet=True).splitlines())

        before = windows()
        self.probe("key", "5", "cmd,shift")  # ⇧⌘G: go to a folder, whose field is a window of its own, late on a slow Mac
        self.until("the field for a folder's path", lambda: windows() > before, limit=20)
        time.sleep(3)
        for way in ("type", "paste"):  # a person does either; not every Mac here takes the typing in this field
            self.probe(way, SHOP)
            time.sleep(3)
            self.picture("choosing-the-folder")
            self.probe("key", "36")
            time.sleep(4)
            if windows() <= before:
                break
        self.picture("the-folder-chosen")
        self.probe("key", "36")
        self.until("the folder window goes", lambda: self.words() and folder_window not in self.words(), limit=30)
        self.sees("shop")
        self.picture("the-chosen-folder-is-the-project")
        self.quit_window()

    def person(self):
        """What a person has before Colia: git, a project, Claude Code used in it, with a setting of their own."""
        for key, value in (("user.name", "Ola"), ("user.email", "ola@example.com"), ("init.defaultBranch", "main")):
            self.run("git", "config", "--global", key, value)
        if not os.path.exists(SHOP):
            os.mkdir(SHOP)
            with open(SHOP + "/README.md", "w") as f:
                f.write("# Shop\n")
            for words in (("init", "-q"), ("add", "-A"), ("commit", "-qm", "The first page")):
                self.run("git", *words, cwd=SHOP)
        os.makedirs(HOME + "/.local/bin", exist_ok=True)
        shutil.copy(SOURCE + "/claude", HOME + "/.local/bin/claude")
        talk = HOME + "/.claude/projects/" + re.sub(r"[^A-Za-z0-9]", "-", SHOP)
        os.makedirs(talk, exist_ok=True)
        with open(talk + "/5d0c0f5e-0000-4000-8000-000000000001.jsonl", "w") as f:
            f.write(json.dumps({"type": "user", "cwd": SHOP, "message": {"role": "user", "content": "Hello"}}) + "\n")
        if not os.path.exists(HOME + "/.claude/settings.json"):
            with open(HOME + "/.claude/settings.json", "w") as f:
                json.dump({"model": "opus", "hooks": {"Stop": [{"hooks": [
                    {"type": "command", "command": "true # the person's own"}]}]}}, f)

    def running(self, commit):
        self.until(f"the helper of build {commit}", lambda: re.search(
            r"build: (\w+)", self.colia("daemon", "status", ok=False, quiet=True) or "") and commit.startswith(
            re.search(r"build: (\w+)", self.colia("daemon", "status", quiet=True)).group(1)[:7]), limit=90)

    def tasks(self):
        found = {}
        folder = SHOP + "/.colia/tasks"
        for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
            if name.endswith(".md"):
                with open(os.path.join(folder, name), encoding="utf-8") as f:
                    text = f.read()
                title, status = (re.search(rf"^{k}: (.*)$", text, re.M) for k in ("title", "status"))
                found[name[:-3]] = (title.group(1).strip('"'), status.group(1))
        return found

    @alone
    def first_task(self):
        """The first task is typed, an agent does it, and it waits for the person"""
        self.since = self.so_far()
        # A click first: in 0.1.0-preview.2 the cursor stands in a second field, under this one.
        self.probe("field", self.pid(), "What should I do?")
        self.probe("type", "Write a greeting")
        time.sleep(1)
        self.picture("first-task-typed")
        self.presses("Start")
        self.until("the task is there", lambda: "Write a greeting" in [t for t, _ in self.tasks().values()], limit=40)
        self.picture("first-task-started")
        self.in_review()
        self.until("the agent's turn ends", self.turns, limit=60)
        self.picture("first-task-waits")
        if not self.run("git", "log", "--all", "--oneline", "--grep", "Add a greeting", cwd=SHOP).strip():
            raise Red("the agent's commit is in no branch of the project")

    @alone
    def first_task_seen(self):
        """The window says that the first task waits for the person"""
        if ("Write a greeting", "review") not in self.tasks().values():
            raise NotReached("the task did not come so far")
        self.sees("Write a greeting")
        self.until("the window says that the task waits", lambda: re.search(
            "waiting for your review|Work to check", self.words()), limit=30)

    @alone
    def first_task_heard(self):
        """Colia heard each step of the agent, from its start to the end of its turn"""
        if not self.turns():
            raise NotReached("the agent ended no turn")
        self.heard(self.since, "SessionStart", "UserPromptSubmit", "PreToolUse", "PostToolUse", "Stop")

    def agent_said(self):
        if not os.path.exists(HOME + "/stand-in.log"):
            return ""
        with open(HOME + "/stand-in.log", encoding="utf-8") as f:
            return f.read()

    def in_review(self):
        self.until("the task waits for the person",
                   lambda: ("Write a greeting", "review") in self.tasks().values(), limit=120)

    def turns(self):
        """How many turns the agent has ended, Colia's `Stop` included."""
        return self.agent_said().count("the turn is over")

    def heard(self, since, *events):
        """Colia heard the agent: no line of its for Claude Code is missing or failed, and each event is in its own log.
        Colia answers a call it does not trust with an empty 200, so only that log tells. `since`: the log as it was."""
        with open(HOME + "/.claude/settings.json", encoding="utf-8") as f:
            hooks = json.load(f).get("hooks", {})
        for event in events:
            own = [h for group in hooks.get(event, []) for h in group["hooks"]
                   if re.search("colia|:7717/", json.dumps(h), re.I)]
            if not own:
                raise Red(f"Claude Code's settings have no line of Colia's for {event}")
        failed = re.search(r"^[\d.]+ (hook \w+ failed: .*)$", self.agent_said()[since[0]:], re.M)
        if failed:
            raise Red(f"for the agent, Colia's {failed.group(1)}")
        self.until("Colia's log has the agent's " + ", ".join(events),
                   lambda: all(self.events().count(e) > since[1].count(e) for e in events), limit=20)

    def events(self):
        said = self.colia("events", "--limit", "500", cwd=SHOP, quiet=True)
        return re.findall(r"^\S+\t\S+\t(\w+)", said, re.M)

    def so_far(self):
        return len(self.agent_said()), self.events()

    def phone(self):
        """The phone page pairs and shows the project"""
        self.colia("web", "on")
        said = json.loads(self.colia("contract", "intent", '{"phonePair": {}}', quiet=True))
        code = (said.get("accepted") or said)["secret"]
        pair = '[...document.querySelectorAll("button")].find(b => b.textContent.trim() === "Pair").click(); "paired"'
        self.shots += 1
        path = os.path.join(self.out, f"{self.shots:02d}-phone-page.png")
        page = self.probe("web", f"http://127.0.0.1:7719/#pair={code}", pair, path, quiet=True)
        self.log("the page: " + page.replace(code, "…"))
        if "shop" not in page:
            raise Red("the paired page does not show the project")

    def removal(self):
        """`colia uninstall` takes away what it promises and leaves the person's work"""
        before = self.tasks()
        self.quit_window()
        self.colia("uninstall")
        said = self.colia("uninstall", "--yes", "--data", limit=120)
        shutil.rmtree(APP)
        time.sleep(3)
        left = [p for p in (HOME + "/.colia", AGENT) if os.path.exists(p)]
        with open(HOME + "/.claude/settings.json", encoding="utf-8") as f:
            settings = f.read()
        if re.search("colia|:7717/", settings, re.I):
            left.append("Colia's lines in Claude Code's settings")
        skills = HOME + "/.claude/skills"
        left += [s for s in (os.listdir(skills) if os.path.isdir(skills) else []) if s.startswith("colia")]
        left += re.findall(r".*/coliad?\b.*", self.run("ps", "-axo", "args=", quiet=True))
        hooks = self.run("grep", "-rl", "colia", SHOP + "/.git/hooks", ok=False, quiet=True)
        left += hooks.split()
        if left:
            raise Red(f"left behind: {left}")
        if "the person's own" not in settings or json.loads(settings).get("model") != "opus":
            raise Red(f"the person's own settings are changed: {settings[:300]}")
        if self.tasks() != before or not before:
            raise Red(f"the tasks changed: {before} → {self.tasks()}")
        if "greeting" not in self.run("git", "branch", "--list", cwd=SHOP):
            raise Red("the task's branch is gone")
        self.picture("removed")
        return "tasks, branches and the person's own settings stay" if "Done." in said else "said no “Done.”"

    # The upgrade.

    def older(self):
        """The older release holds a project, two tasks and a talk with an agent"""
        if not self.args.old:
            raise NotRun("there is no release before this one to upgrade from")
        shutil.rmtree(SHOP, ignore_errors=True)
        for path in (HOME + "/.claude", HOME + "/.colia", HOME + "/stand-in.log"):
            shutil.rmtree(path, ignore_errors=True) if os.path.isdir(path) else os.path.exists(path) and os.remove(path)
        self.quit_window()
        self.forget_the_window()
        self.install(self.args.old, marked=False)
        self.person()
        try:
            self.through_the_welcome()
        except RedGoesOn:  # the older release's own matter
            pass
        self.colia("add", "A task for later", cwd=SHOP)
        first = json.loads(self.colia("add", "Write a greeting", "--json", cwd=SHOP))["id"]
        self.colia("go", first, cwd=SHOP)
        # How far the older release's agent came is not this release's matter: in preview.1 from a .dmg an agent has no
        # `colia` to hand its task in with. Whatever stands there then has to stand there after the upgrade.
        self.until("the agent's turn ends", lambda: re.search("I wrote greeting|could not be handed in", self.agent_said()),
                   limit=120)
        time.sleep(3)
        self.colia("say", "Is the greeting friendly enough?", cwd=SHOP)
        note = ""
        try:
            self.talk("Please keep it short")
        except Red as e:  # the older release's own matter again, but worth knowing
            note = f"in the older release {e}"
            self.look_at_the_agent()
        self.picture("older-release")
        self.before = (self.tasks(), self.colia("channel", cwd=SHOP), self.name())
        return note

    def name(self):
        found = re.search(r"@\w+", self.colia("ls", cwd=SHOP, ok=False))
        return found.group(0) if found else None

    def talk(self, words):
        name = self.until("the agent is in `colia ls`", self.name, limit=30)
        self.colia("tell", name, words, cwd=SHOP)
        self.until(f"the agent answers “{words}”",
                   lambda: "Noted: " + words in self.agent_said(), limit=90)

    def newer(self):
        """The newer release goes over it and takes over by itself, or by its own button"""
        self.quit_window()
        self.install(self.args.new, marked=False)
        self.open_window()
        self.picture("newer-release-opened")
        how = "by itself"
        try:
            self.running(self.commit)
        except Red:
            try:
                self.presses("Restart")
                self.running(self.commit)
                how = "after its button Restart"
            except Red as e:
                self.colia("daemon", "restart", limit=120)
                self.running(self.commit)
                time.sleep(5)
                raise RedGoesOn(
                    "the window is new, but Colia's older background helper went on working behind it, and nothing offered to "
                    f"restart it ({e}). The test restarted it by hand, so the next step says whether the work is kept")
        time.sleep(5)
        self.picture("newer-release")
        return how

    @alone
    def kept(self):
        """The project, both tasks and the talk are still there, and the agent goes on"""
        tasks, channel, name = self.before
        if self.tasks() != tasks:
            raise Red(f"the tasks changed: {tasks} → {self.tasks()}")
        if "shop" not in self.colia("projects"):
            raise Red("the project is gone")
        now = self.colia("channel", cwd=SHOP)
        # A post is `12  @otter  2 min ago: words`: its age changes, its number, author and words do not.
        posts = [set(re.findall(r"^(\d+)  (\S+)  [^:]*: (.*)$", text, re.M)) for text in (channel, now)]
        if not any("friendly enough" in words for _, _, words in posts[0]) or posts[0] - posts[1]:
            raise Red(f"gone from the channel: {posts[0] - posts[1] or 'the question, already before the upgrade'}")
        if self.name() != name:
            raise Red(f"the agent was {name}, now it is {self.name()}")
        self.since, turns = self.so_far(), self.turns()
        self.talk("Thank you")
        self.until("the agent's turn ends", lambda: self.turns() > turns, limit=60)
        self.picture("after-the-upgrade")

    @alone
    def kept_heard(self):
        """After the upgrade Colia still hears the agent"""
        self.answered()
        self.heard(self.since, "UserPromptSubmit", "Stop")

    def answered(self):
        if "Noted: Thank you" not in self.agent_said():
            raise NotReached("the agent was not asked, or did not answer")

    @alone
    def kept_answer(self):
        """After the upgrade the window shows the task and the agent's new answer"""
        self.answered()
        self.sees("Write a greeting")
        self.sees("Noted: Thank you")

    @alone
    def kept_talk(self):
        """After the upgrade the window shows what was said before it"""
        self.presses("#shop")
        self.sees("Is the greeting friendly enough?")
        self.picture("the-talk")

    @alone
    def kept_later(self):
        """After the upgrade the window shows the second task"""
        if "A task for later" not in self.words():
            self.presses("Backlog")
        self.sees("A task for later")
        self.picture("the-second-task")

    # The whole.

    def all(self):
        first = (self.gatekeeper, self.welcome_bare, self.set_up, self.first_task, self.first_task_seen, self.first_task_heard,
                 self.phone)
        upgrade = (self.older, self.newer, self.kept, self.kept_heard, self.kept_answer, self.kept_talk, self.kept_later)
        self.since = (0, [])
        self.part("package", self.download, self.packages, self.broken)
        if self.args.here:
            pass
        elif not hasattr(self, "commit"):
            self.unreached("everything else", "the package was red", self.reader, *first, self.removal, *upgrade, self.folder)
        else:
            self.part("first", self.reader, *first)
            if os.path.exists(self.probe_path):
                self.part("trial", self.signed_trial)
            if self.tasks():
                self.part("removal", self.removal)
            else:
                self.unreached("removal", "there was no task whose stay could be checked", self.removal)
            if self.red:  # the upgrade starts from a Mac without Colia, however far the first part came
                for words in (["osascript", "-e", 'quit app "Colia"'], [MACOS + "colia", "uninstall", "--yes", "--data"]):
                    self.run(*words, ok=False) if os.path.exists(APP) else None
            if os.path.exists(self.probe_path):
                self.part("upgrade", *upgrade)
                self.part("folder", self.folder)
            else:
                self.unreached("upgrade and folder", "the program that reads the window was not built", *upgrade, self.folder)
        self.report()
        shutil.rmtree(self.work, ignore_errors=True)
        return 1 if self.red else 0

    def report(self):
        system = subprocess.run(["sw_vers", "-productVersion"], stdout=subprocess.PIPE, universal_newlines=True).stdout
        other = "Intel" if self.chip == "arm64" else "Apple silicon"
        what = "RED at " + "; ".join(self.red) if self.red else "green"
        what += "; not run: " + "; ".join(self.not_run) if self.not_run else ""
        what += "; but " + "; ".join(self.asides) if self.asides else ""
        ran = f"Really run on {CHIPS[self.chip]}, macOS {system.strip()}" if self.opened else "Nothing was started"
        looked = ""
        if hasattr(self, "commit"):  # only then the files were opened and found whole
            parts = "file" if len(self.images[self.args.new]) > 1 else "part"
            looked = f" {'The package' if self.args.here else f'The {other} {parts}'} checked without running."
        line = f"{ran}: {what}.{looked} {self.args.new}, {time.time() - self.started:.0f} s."
        with open(os.path.join(self.out, "report.md"), "w", encoding="utf-8") as f:
            f.write(line + "\n\n| | Part | Step | | Seconds |\n|---|---|---|---|---|\n")
            for state, name, about, more, took in self.rows:
                f.write(f"| {state} | {name} | {about} | {more.replace('|', '/').replace(chr(10), ' ')[:400]} | {took:.0f} |\n")
            f.write("\nNot covered:\n" + "".join(f"- {words}\n" for words in NOT_COVERED))
        if os.environ.get("GITHUB_OUTPUT"):
            with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
                f.write(f"line={line}\n")
        print(line)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--new", required=True, help="the release's tag")
    p.add_argument("--old", help="the tag it is an upgrade from; without one the upgrade is not run")
    p.add_argument("--here", action="store_true", help="only the package: nothing is installed or started")
    p.add_argument("out")
    args = p.parse_args()
    if not args.here and (os.environ.get("GITHUB_ACTIONS"), os.environ.get("RUNNER_ENVIRONMENT")) != ("true", "github-hosted"):
        sys.exit("test.py: this installs and removes Colia for real, so it runs only on a Mac GitHub lends; --here for the package")
    sys.exit(Test(args).all())


main()
