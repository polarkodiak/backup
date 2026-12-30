"""Follow the recovery guides like a person would, after every combination of losses, and see what is left.

docs.py checks what the guides say. This test does what they say, in their order, and follows their links. It knows what
the person has: drives, sheets, a phone, a Mac, the internet. Each instruction can need something, take it away or bring
it back. The test fails if a step needs something that is gone, if it takes away the last readable copy of the files, or
if something that someone else may know still works at the end.

Every sentence that tells the person to run, remove, disconnect or replace something, or to go somewhere else, must have
a meaning in MEANINGS. So nobody can add such an instruction without deciding here what it does.

With the names of losses as arguments, it shows every step of that one story: python3 test/guide.py "Sheet 1 is lost" """
import functools
import itertools
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]

DANGER = re.compile(
    r"\b(eras\w*|delet\w*|eject\w*|unplug\w*|disconnect\w*|restart\w*|shut\w* down|turn\w* (?:\S+ )?(?:\S+ )?off|cross\w* out|mov(?:e|es|ing)\b"
    r"|renam\w*|replac\w*|trash|throw|sell|reset|wipe\w*|remov(?:e|es|ing)\b|overwrit\w*|rm |mv |disable|switch\w* off)", re.I)
NEGATED = re.compile(r"\b(never|don't|doesn't|can't|not|nothing|nobody|no|without|none)\b[^.;:]*$", re.I)
COMMAND = re.compile(r"\b(?:[Rr]un|[Uu]se|with|[Tt]hen) `rrbackup ([a-z]+(?: --[a-z-]+)*)`|^RUN rrbackup ([a-z]+(?: --[a-z-]+)*)")
LINK = re.compile(r"\]\((README\.md|RECOVERY\.md|BY-HAND\.md)?#([a-z0-9-]+)\)")


class Wrong(Exception):
    pass


class Message(Exception):
    """rrbackup shows its message now."""


class Unknown(Exception):
    """Nothing can show the person what is wrong in this story."""


@functools.lru_cache(None)
def sentences(text):
    """The sentences of a point, with each command block as one sentence of its own."""
    return tuple(split(text))


def split(text):
    text = re.sub(r"(?ms)^ *```\w+\n(.*?)^ *```$", lambda m: "\n\nRUN " + " ; ".join(line.strip() for line in m[1].strip().splitlines()) + "\n\n", text)
    text = re.sub(r"(?m)^( *\|.*)$", r"\n\1\n", text)
    for part in re.split(r"\n\s*\n", text):
        part = " ".join(part.split())
        if part.startswith(("RUN ", "|")):
            yield part
        else:
            yield from filter(None, re.split(r"(?<=[.?!:])(?:\*\*)?\s+(?=[\"A-Z*\[`(])|(?<=[.?!])\*\*\s+", part))


def outline(lines):
    """A section as a list of points. A point has its text and the points inside it."""
    top, stack, code = [], [], False
    for line in lines:
        code ^= line.strip().startswith("```")
        found = None if code else re.match(r"( *)(?:(\d+)\.|-) +(.*)", line)
        depth = len(line) - len(line.lstrip())
        if found:
            while stack and stack[-1][0] >= len(found[1]):
                stack.pop()
            point = dict(number=int(found[2] or 0), text=[found[3]], inside=[])
            (stack[-1][1]["inside"] if stack else top).append(point)
            stack.append((len(found[1]), point))
        else:
            if line.strip() and not code and "```" not in line:
                while stack and depth <= stack[-1][0]:
                    stack.pop()
            if stack:
                stack[-1][1]["text"].append(line)
            elif top and not top[-1]["number"] and top[-1].get("plain"):
                top[-1]["text"].append(line)
            else:
                top.append(dict(number=0, text=[line], inside=[], plain=True))
    return [point for point in top if "".join(point["text"]).strip()]


def anchor(heading):
    return re.sub(r"[^a-z0-9 -]", "", heading.lower()).replace(" ", "-")


def sections(text):
    """The lines under each heading, by the name that links use for it. A subsection isn't part of the one above."""
    result, name, code = {}, "", False
    for line in text.splitlines():
        code ^= line.strip().startswith("```")
        if not code and re.match("#+ ", line):
            name = anchor(line.lstrip("# "))
            result[name] = []
        elif name:
            result[name].append(line)
    return result


# What can happen --------------------------------------------------------------------

# What someone has while all is well. "drive open" means that the drive is connected and unlocked at this moment.
FULL = {"drive", "drive open", "Second Copy", "Records", "online", "Mac", "own files", "records", "rrbackup", "Apple's tools",
        "phone", "value", "earlier values", "all files", "paper record", "internet", "GitHub", "reviewer"}
SHEET_1, SHEET_2 = {"Keys 1", "Drive 1", "Copy 1", "FileVault 1"}, {"Access 1", "Main 1", "way in 1", "installer"}
# "Keys" are Crypt, Salt and Restic. The number changes when a password is replaced. "way in" is the second factor.
TYPED = {"Keys 1", "Drive 1", "Copy 1", "Access 1", "account 1"}
# Each loss: what is gone, what is no longer on paper, and what someone else may know from then on.
LOSSES = {
    "the drive is broken": ({"drive", "drive open"}, set(), set()),
    "the drive is locked": ({"drive open"}, set(), set()),
    "Second Copy is lost": ({"Second Copy"}, set(), set()),
    "Records is lost": ({"Records"}, set(), set()),
    "the online backup is gone": ({"online"}, set(), {"Access 1"}),
    "the online backup is damaged": ({"online"}, set(), set()),
    "files were deleted": ({"all files"}, set(), set()),
    "the Mac is broken": ({"Mac", "own files", "records", "rrbackup", "Apple's tools", "drive open"}, set(), set()),
    "the Mac is stolen": ({"Mac", "own files", "records", "rrbackup", "Apple's tools", "drive open"}, set(), TYPED),
    "the Mac may be infected": (set(), set(), TYPED),
    "Sheet 1 is lost": (set(), SHEET_1, SHEET_1),
    "Sheet 2 is lost": (set(), SHEET_2, SHEET_2 - {"installer"}),
    "the phone is lost": ({"phone"}, set(), {"way in 1"}),
    "the phone is lost with passwords on it": ({"phone"}, set(), TYPED | {"way in 1"}),
    "the last value is lost": ({"value"}, set(), set()),
    "every value is lost": ({"value", "earlier values"}, set(), set()),
    "the paper record is lost": ({"paper record"}, set(), set()),
    "there is no internet": ({"internet"}, set(), set()),
    "GitHub is gone": ({"GitHub"}, set(), set()),
}


# What shows only in a message.
SSH_KEY = "someone added an SSH key"
LOSSES[SSH_KEY] = (set(), set(), {"Access 1"})


class Person:
    def __init__(self, provider, guide, losses):
        self.provider, self.guide, self.losses = provider, guide, set(losses)
        self.has, self.paper, self.known = set(FULL), SHEET_1 | SHEET_2, set()
        for loss in losses:
            gone, unwritten, known = LOSSES[loss]
            self.has -= gone
            self.paper = self.paper - unwritten
            self.known |= known
        if provider == "hetzner":
            self.has.add("snapshots")
        else:  # There is only one login.
            self.paper, self.known = self.paper - {"Main 1"}, self.known - {"Main 1"}
        # What opens each thing now.
        self.opens = {"drive": "Drive 1", "Second Copy": "Copy 1", "Records": "Drive 1", "online": "Keys 1", "snapshots": "Keys 1",
                      "login": "Access 1", "account": "account 1", "second factor": "way in 1", "Mac": "FileVault 1"}
        if provider == "hetzner":
            self.opens["main login"] = "Main 1"
        self.message, self.hidden = None, set()
        # What someone who could log in may have left behind.
        self.traces = {"an open connection", "other ways in", "SSH keys"} if self.known & {"Access 1", "Main 1", "account 1"} else set()
        # While Hetzner makes automatic snapshots of an empty or damaged Storage Box, they push out the good ones.
        self.pushing = provider == "hetzner" and "online" not in self.has
        # What is still to be done: a backup of the drive as it is now, a saved inventory, a compared copy, an offline copy.
        self.open = set()
        self.blank, self.sets, self.limited, self.unsafe = None, 1, False, "the Mac may be infected" in losses
        self.trail, self.path, self.done, self.wrong = [], [], set(), []
        # Whether the unsafe Mac is off the network, whether the storage can be reached from the internet, and with the everyday login.
        self.isolated, self.reachable, self.everyday, self.keys_found, self.leaving = False, True, True, False, False
        # Once a login has been shut, it may never work again with a password that someone else may know. Not even for a moment.
        self.shut = False

    def fail(self, what):
        """Note what is wrong here, and go on to see what else is."""
        self.wrong.append((what, self.trail[-1] if self.trail else ""))

    def readable(self, place):
        return place in self.has and (self.opens[place] in self.paper or place + " open" in self.has)

    def copies(self):
        """Where the files can still be read, now or later."""
        return {place for place in ("drive", "Second Copy", "online", "snapshots") if self.readable(place)}

    def secret(self, name):
        """The newest password of this kind that is on paper."""
        return max((word for word in self.paper if word.startswith(name)), key=lambda word: int(word.split()[-1]), default=None)

    def need(self, *options):
        if not self.has & set(options):
            self.fail(f"needs {' or '.join(options)}")

    def unlock(self, place):
        self.need(place)
        if place in self.has and not self.readable(place):
            self.fail(f"needs the password of {place}")

    def lose(self, *things):
        before = self.copies()
        locked = "drive open" in things and "drive open" in self.has and self.opens["drive"] not in self.paper
        self.has -= set(things)
        if before and not self.copies():
            self.fail(f"takes away the last readable copy of the files: {', '.join(sorted(before))}")
        elif locked:
            self.fail("locks a drive whose password is lost")

    def gain(self, *things):
        self.has |= set(things)

    # Following the text

    def go(self, page, name, points=None):
        """Do what a section says, or only some of its points. Nothing on the recovery page is done twice."""
        if (page, name) in self.path:
            return  # A section that refers to itself through another one. The person is already doing it.
        if self.limited:
            return
        self.path.append((page, name))
        if name in STEPS:
            self.trail.append(f"does {name}")
            STEPS[name](self)
        else:
            for number, point in enumerate(self.guide[page][name]):
                if points is not None and point["number"] not in points:
                    continue
                key = (page, name, point["number"] or -number)
                if page == "RECOVERY.md" and point["number"]:
                    if key in self.done:
                        continue
                    self.done.add(key)
                try:
                    self.do(page, point)
                except Message:
                    self.done.discard(key)
                    raise
                if self.leaving:  # The rest of this section is for others.
                    self.leaving = False
                    break
        self.path.pop()

    def do(self, page, point):
        """One point and the points inside it. Returns whether its condition was met."""
        for sentence in sentences("\n".join(point["text"])):
            for words, test in BRANCHES.items():
                if (sentence.startswith(words) or sentence[:1] in "*`" and sentence.lstrip("*`").startswith(words.lstrip("*`"))) and not test(self):
                    return False
            self.follow(page, sentence)
        first = "first of these that" in " ".join(point["text"])
        for inner in point["inside"]:
            if self.do(page, inner) and first and "do the next one that fits" not in " ".join(inner["text"]):
                break
        return True

    def follow(self, page, sentence):
        meaning = meaning_of(sentence)
        if not meaning or self.limited:
            return
        self.trail.append(f"[{self.path[-1][1] if self.path else ''}] {sentence}")
        when, acts = meaning
        if when and not when(self):
            self.trail.pop()
            return
        if self.unsafe and not self.hidden and not self.isolated and isolate not in acts and acts != ["see"] \
                and self.path and self.path[-1][1] in ("save-an-unlocked-drive", "the-mac-may-not-be-safe"):
            self.fail("does something else while the Mac that may hold malware is still on the network")
        for act in acts:
            if act == "go":
                for page_name, name in LINK.findall(sentence):
                    self.go(page_name or page, name, POINTS.get(next((words for words in POINTS if words in sentence), None)))
            elif act == "run":
                for one, two in COMMAND.findall(sentence):
                    self.run(one or two)
            elif act != "see":
                act(self)
            self.exposed()

    def exposed(self):
        """Someone who can log in can delete the backup in a moment. So this is looked at after everything the person does."""
        if self.shut and not self.hidden:
            working = [name for name, works in (("login", self.everyday), ("main login", self.reachable)) if works and self.opens.get(name) in self.known]
            if working:
                self.fail(f"a password that someone else may know works again for: {', '.join(working)}")

    def run(self, command):
        name, *options = command.split()
        self.need("Mac")
        self.need("rrbackup")
        COMMANDS[name](self, options)


def risky(sentence):
    return any(not NEGATED.search(sentence[:m.start()]) for m in DANGER.finditer(sentence))


def tasks(sentence):
    """Whether this sentence tells the person something that needs a meaning."""
    return bool(risky(sentence) or LINK.search(sentence) or COMMAND.search(sentence))


@functools.lru_cache(None)
def meaning_of(sentence):
    for words, when, *acts in MEANINGS:
        if re.search(words, sentence):
            USED.add(words)
            return when, acts
    # A row of the message table that only refers to something else. Rows that say more need a meaning too.
    if tasks(sentence) and not (sentence.startswith("| `") and not risky(sentence)):
        raise Wrong("has no meaning in test/guide.py: " + sentence)
    return None


# What the instructions do -----------------------------------------------------------

def happened(*losses):
    return lambda p: any(loss.startswith(losses) for loss in p.losses - p.hidden)


def lacks(*things):
    return lambda p: bool(set(things) - p.has)


def got(*things):
    return lambda p: p.has >= set(things)


def known(*names):
    return lambda p: any(p.opens[name] in p.known for name in names)


def every(*tests):
    return lambda p: all(test(p) for test in tests)


def some(*tests):
    return lambda p: any(test(p) for test in tests)


def need(*things):
    return lambda p: [p.need(thing) for thing in things]


def gain(*things):
    return lambda p: p.gain(*things)


def lose(*things):
    return lambda p: p.lose(*things)


never = lambda p: False


def account(p):
    """The provider's website. Its support helps if both the phone and Sheet 2 are gone, as the first point says."""
    p.need("internet")


def new_passwords(*names):
    """Write only these from a new set on paper."""
    def act(p):
        p.need("rrbackup")
        p.sets += 1
        p.paper = p.paper | {f"{name} {p.sets}" for name in names}
        if p.unsafe:
            p.known |= {f"{name} {p.sets}" for name in names}
            if not p.hidden:
                p.fail("makes a password on the Mac that may hold malware")
    return act


def isolate(p):
    p.isolated = True


def type_on_unsafe_mac(p):
    """Whatever is typed there is known from then on. So it must open nothing else."""
    name = "Temporary" if "**temporary**" in p.trail[-1] else "Drive"
    if name != "Temporary":
        p.fail("types a password that opens something else on the Mac that may hold malware")
    if not p.isolated:
        p.fail("types a password on a Mac that may hold malware and is on the network")
    p.known.add(p.secret(name))


def fill_rescue(p):
    p.unlock("Rescue")
    if "drive open" not in p.has:
        p.fail("needs the drive that is still unlocked")
    p.gain("Rescue files")


def close_storage(p):
    account(p)
    p.reachable = p.everyday = False
    p.shut = True


def interim_password(p):
    p.opens["login"] = "interim"
    p.shut = True


def end_connections(p):
    """Only the provider can do this. It lasts only if nobody can open a new one meanwhile."""
    account(p)
    if {p.opens["login"], p.opens.get("main login")} & p.known:
        if p.hidden:
            return  # The person can't know yet that the new password isn't safe either.
        p.fail("ends the open connections while someone knows a password for new ones")
    if p.provider == "hetzner" and p.reachable:
        p.fail("ends the open connections while the storage can still be reached")
    p.traces.discard("an open connection")


def open_storage(everyday):
    """With an SSH key, someone can log in as soon as the storage can be reached."""
    def act(p):
        account(p)
        if everyday and p.traces & {"SSH keys", "an open connection"} and not p.hidden:
            p.fail("turns on the login to the backup, although an intruder may still get in")
        p.reachable, p.everyday = True, p.everyday or everyday
        if "SSH keys" in p.traces:
            p.traces.add("an open connection")
    return act


def close_again(p):
    if p.keys_found:
        p.reachable = p.provider != "hetzner"
        end_connections(p)
        p.reachable = True
        find_keys(p)


def set_password(place, name):
    """Replace the password of something with the newest one on paper."""
    def act(p):
        if place == "main login" and p.provider != "hetzner":
            return
        if place in p.has or place in ("login", "main login", "account", "second factor"):
            if p.secret(name):
                p.opens[place] = p.secret(name)
            else:
                p.fail(f"has no {name} password for {place}")
    return act


def new_account_password(p):
    account(p)
    p.opens["account"] = "account 2"


def clean(*traces):
    def act(p):
        account(p)
        p.traces -= set(traces)
    return act


def no_new_snapshots(p):
    account(p)
    p.pushing = False


def new_second_factor(p):
    account(p)
    p.gain("phone")
    p.opens["second factor"] = "way in 2"
    p.paper = p.paper | {"way in 2"}


def drive_passwords(p):
    """New ones for each drive that can still be unlocked."""
    new_passwords("Drive", "Copy")(p)
    for place in ("drive", "Second Copy", "Records"):
        if p.readable(place):
            set_password(place, "Copy" if place == "Second Copy" else "Drive")(p)
    p.blank = p.blank and p.secret("Drive")


def drives_need_passwords(p):
    return any(p.opens[place] in p.known or p.opens[place] not in p.paper for place in ("drive", "Second Copy", "Records"))


def new_vault_key(p):
    p.need("Mac")
    p.sets += 1
    p.paper = p.paper | {f"FileVault {p.sets}"}
    p.opens["Mac"] = f"FileVault {p.sets}"


def log_in(p):
    """rrbackup logs in to the storage and opens the backup."""
    if p.message:
        raise Message
    p.need("internet")
    p.need("online")
    if not p.secret("Access") or p.secret("Access") != p.opens["login"]:
        p.fail("needs the Access password")
    if not p.everyday:
        p.fail("needs the login to the backup, which is turned off")
    if not p.readable("online"):
        p.fail("needs Crypt, Salt and Restic")


def make_drive(p):
    """An empty drive, encrypted with a password that is on paper."""
    if not p.secret("Drive"):
        p.fail("needs a Drive password on paper")
    p.blank = p.secret("Drive")


def fill_drive(p):
    """Files arrive on the empty drive. From then on it is the drive with the files."""
    if not p.blank:
        p.fail("needs an empty encrypted drive")
    p.opens["drive"] = p.blank
    p.gain("drive", "drive open", "all files")
    p.open |= {"a backup of the new drive", "a comparison of the files that were copied by hand"}


def by_rrbackup(p):
    """A restore compares every file by itself."""
    if "drive" not in p.has:
        fill_drive(p)
        p.open.discard("a comparison of the files that were copied by hand")
    elif "all files" not in p.has:
        p.gain("all files")
        p.open.add("a backup of the new drive")


def restored(p, options=()):
    log_in(p)
    by_rrbackup(p)


def recovered(p, options=()):
    p.unlock("Records")
    p.need("value")
    restored(p)
    p.gain("records")


def rescued(p, options=()):
    account(p)
    if p.secret("Main") != p.opens["main login"]:
        p.fail("needs the Main password")
    if not p.reachable:
        p.fail("needs the storage, which can't be reached")
    p.unlock("snapshots")
    if p.pushing:
        p.fail("automatic snapshots still push out the good ones")
    by_rrbackup(p)


def reconnected(p, options=()):
    log_in(p)
    p.unlock("drive")
    if "records" in p.has:
        p.fail("rrbackup reconnect, although this Mac has records")
    p.gain("records", "value")
    p.open.add("a saved inventory")


def backed_up(p, options=()):
    log_in(p)
    p.unlock("drive")
    p.need("records")
    p.need("value", "earlier values")
    p.gain("paper record", "value")
    p.open.discard("a backup of the new drive")
    p.open.add("a saved inventory")


def started(p, options=()):
    p.need("internet")
    p.unlock("drive")
    p.unlock("online")
    if "records" in p.has:
        p.fail("rrbackup start, although this Mac has the records of another backup")
    p.gain("records", "value")
    p.open |= {"a backup of the new drive", "a saved inventory", "an offline copy of the new backup"}


def saved_inventory(p, options=()):
    p.need("records")
    p.need("value")
    p.unlock("Records")
    p.open.discard("a saved inventory")


def checked(p, options=()):
    log_in(p)
    if "--data-only" not in options:
        p.need("records")
        p.need("value")


def compared(p, options=()):
    p.unlock("drive")
    if "--offline" in options:
        p.need("records")
        p.unlock("Second Copy")
        p.open.discard("an offline copy of the new backup")
    p.open.discard("a comparison of the files that were copied by hand")


def find_keys(p, options=()):
    p.need("internet")
    if p.provider == "hetzner" and p.secret("Main") != p.opens["main login"]:
        p.fail("needs the Main password")
    if p.provider != "hetzner" and p.secret("Access") != p.opens["login"]:
        p.fail("needs the Access password")
    if not p.reachable:
        p.fail("needs the storage, which can't be reached")
    p.keys_found = "SSH keys" in p.traces
    p.traces.discard("SSH keys")
    if p.keys_found:  # Someone may have used one of them until now.
        p.traces.add("an open connection")


COMMANDS = {"restore": restored, "recover": recovered, "rescue": rescued, "reconnect": reconnected, "backup": backed_up, "start": started,
            "records": saved_inventory, "list": lambda p, options: log_in(p), "find": lambda p, options: log_in(p), "check": checked,
            "compare": compared, "passwords": lambda p, options: None, "keys": find_keys}


def can_install(p):
    return p.readable("Second Copy") and "installer" in p.paper or p.has >= {"GitHub", "reviewer", "internet"}


def install(p):
    """From Second Copy with the value on Sheet 2, or from GitHub with the reviewer's value."""
    p.need("Mac")
    p.need("Apple's tools", "internet")
    if can_install(p):
        p.gain("Apple's tools", "rrbackup")


def without_rrbackup(p):
    """The end of the recovery page: only restic, rclone and the sheets. Nothing else is possible then."""
    before = p.shut and "Mac" in p.has
    for sentence in [sentence for point in p.guide["RECOVERY.md"]["restore-without-rrbackup"] if not point["number"] for sentence in sentences("\n".join(point["text"]))]:
        p.follow("RECOVERY.md", sentence)
    main = p.provider == "hetzner" and p.reachable and not p.everyday
    name, login = ("Main", "main login") if main else ("Access", "login")
    needed = not p.readable("drive") and not p.readable("Second Copy")
    if main and "SSH keys" in p.traces:  # The block shows them. Then the page says what to do before anything else.
        words = " ".join(line for point in p.guide["BY-HAND.md"]["step-3-open-your-backup"] for line in point["text"])
        if re.search(r"turn off \*\*SSH Support.* again, ask Hetzner to remove the folder `.ssh`, and wait", words):
            p.traces -= {"SSH keys", "an open connection"}
    if before and needed and not (main or p.everyday and p.opens["login"] != "interim"):
        p.fail("can't restore, because no login works that is on paper")
    place = "online" if p.readable("online") else "snapshots" if main and p.readable("snapshots") else None
    if place and p.opens[login] in p.paper and p.secret(name) == p.opens[login] and not p.readable("drive"):
        p.restored_by_hand = True
        make_drive(p)
        by_rrbackup(p)
    elif before and needed and place:
        p.fail("the files are still there, but nothing restores them")
    if p.shut and p.provider == "hetzner":
        p.trail.append("[get-a-safe-login] turns everything off again")
        p.reachable = p.everyday = False
    p.limited = True


def safe_login(p):
    """From the point after which the person goes back to restoring. The last point is for later."""
    points = p.guide["RECOVERY.md"]["get-a-safe-login"]
    if not p.shut:
        p.fail("needs the storage to be shut first")
    for point in points[:-1]:
        p.do("RECOVERY.md", point)


def by_block(p):
    """The recovery page's own command. It needs nothing but a Mac."""
    p.need("Mac")
    new_password_names = ("Main", "Access") if p.provider == "hetzner" else ("Access",)
    p.sets += 1
    p.paper = p.paper | {f"{name} {p.sets}" for name in new_password_names}


def secure_mac(p):
    """The new one, for as long as the old one may not be safe or is gone."""
    if p.unsafe and "drive open" in p.has and not (p.isolated and last_password_lost(p)):
        p.fail("the drive is still connected to the Mac that may hold malware")
    p.gain("Mac")
    p.has -= {"records", "rrbackup", "Apple's tools"}
    p.unsafe, p.message = False, None
    new_vault_key(p)


def new_storage(p):
    """A second one. The old one stays, but nothing depends on it any more."""
    account(p)
    if p.pushing:
        p.fail("automatic snapshots still push out the good ones")
    if p.traces:
        p.fail(f"a new backup, although an intruder may still have {', '.join(sorted(p.traces))}")
    if p.hidden:
        raise Unknown
    p.message = None
    p.gain("online")
    p.reachable = p.everyday = True
    p.opens["online"], p.opens["login"] = p.secret("Keys"), p.secret("Access")
    if p.provider == "hetzner":
        p.opens["main login"] = p.secret("Main")
    p.gain("empty")


def first_backup(p):
    p.run("backup")
    p.go("README.md", "save-your-inventory")
    p.run("check")
    p.has.discard("empty")


def second_copy(p):
    """Step 8, on the drive that is there or on another one."""
    log_in(p)
    if not p.readable("Second Copy") or p.opens["Second Copy"] in p.known:
        p.go("README.md", "erase-a-drive-and-encrypt-it")
        p.opens["Second Copy"] = p.secret("Copy")
        p.gain("Second Copy")
    p.run("compare --offline")
    p.paper = p.paper | {"installer"}


def renew(p):
    p.run("backup")
    p.go("README.md", "save-your-inventory")
    second_copy(p)


STEPS = {"step-1-secure-the-mac": secure_mac, "step-2-install-rrbackup": install, "step-3-make-the-passwords": lambda p: None,
         "step-5-set-up-the-online-storage": new_storage, "step-6-connect-and-test": lambda p: (p.run("start"), p.go("README.md", "save-your-inventory")),
         "step-7-make-the-first-backup": first_backup, "step-8-prove-that-you-can-restore": second_copy,
         "update-rrbackup": lambda p: p.need("internet"), "renew-the-offline-copy": renew, "restore-without-rrbackup": without_rrbackup, "get-a-safe-login": safe_login, "make-a-new-password-without-rrbackup": by_block}


# What each sentence means -----------------------------------------------------------

def last_password_lost(p):
    """The case of the first row: a drive that must not be locked now."""
    return "drive open" in p.has and "drive" in p.has and p.opens["drive"] not in p.paper


def has_inventory(p):
    return "value" in p.has and p.readable("Records")


def look_online(p):
    """The person tries the online backup, and rrbackup may show its message."""
    if p.message:
        raise Message
    return p.readable("online") and p.opens["login"] in p.paper


def cannot_continue(p):
    look_online(p)
    return not p.readable("online") or p.opens["online"] in p.known


def set_aside(p):
    p.has.discard("records")


def erase_old_mac(p):
    """The old Mac can be the last thing on which something can be read, and nothing here shows how far the person really
    got. So the sentence itself must ask for all of this."""
    for words in ("your files are back and you have opened them", "the new backup has passed step 8",
                  "you have saved everything that exists only on the old Mac"):
        if words not in p.trail[-1]:
            p.fail(f"erases the old Mac without asking whether {words}")


def replug(p):
    """Eject the drive and connect it again."""
    if "drive open" in p.has and p.opens["drive"] not in p.paper:
        p.fail("locks a drive whose password is lost")


def replaced_by_hand(p):
    """Restore from Second Copy has done the first three points of Replace the drive."""
    p.done |= {("RECOVERY.md", "replace-the-drive", number) for number in (1, 2, 3)}


def get_files(p):
    """The two ways that the first point of a new backup names."""
    if look_online(p):
        p.go("RECOVERY.md", "restore-files", range(1, 5))
    elif p.readable("snapshots"):
        p.go("RECOVERY.md", "if-the-online-backup-is-gone", range(1, 5))
    elif p.readable("Second Copy"):
        p.gain("all files")
        p.open.add("a backup of the new drive")


attacked = happened("the online backup is gone")
old_mac = happened("the Mac is stolen", "the Mac may be infected")
drive_gone = lacks("drive")

# Labels of points that are only for some people. The point is skipped if this isn't true.
BRANCHES = {
    "If you have another Mac that you trust,": never, "If you have only this Mac,": lambda p: True,
    "You have already started a new backup on this Mac,": lambda p: "records" in p.has,
    "You can't find Sheet 1, the online backup is gone, or": cannot_continue, "The drive is broken or lost too:": drive_gone,
    "You have a saved inventory and its value (best):": has_inventory, "You have none:": lambda p: not has_inventory(p),
    "From the online backup:": look_online,
    "If that is gone or damaged, from Hetzner's snapshots:": lambda p: p.readable("snapshots"),
    "If nothing is left online, or without Sheet 2": lambda p: True,
    "If rrbackup is installed on this Mac,": lambda p: p.has >= {"Mac", "rrbackup"}, "If it isn't,": lambda p: not p.has >= {"Mac", "rrbackup"},
    "The online backup is gone, or someone may know Crypt": cannot_continue, "This is a new Mac that has no records yet:": lacks("records"),
    "Anything else:": lambda p: True, "Drive or Copy,": drives_need_passwords, "The Mac's FileVault recovery key:": some(known("Mac"), lambda p: p.opens["Mac"] not in p.paper),
    "Crypt, Salt or Restic:": known("online"), "Passwords that were saved on a lost phone or Mac,": never, "A password from Sheet 1 that you typed": never,
    "One copy of Sheet 1 or Sheet 2:": never, "Both copies of Sheet 1:": happened("Sheet 1 is lost"), "Both copies of Sheet 2:": happened("Sheet 2 is lost"),
    "Your paper record:": lacks("paper record"), "The phone with the authenticator app:": lacks("phone"),
    "`Second Copy`:": lambda p: not p.readable("Second Copy"), "`Records`:": lambda p: not p.readable("Records"),
    "If neither works, something else": lacks("value"), "Backups with no record:": never, "Backups that are missing:": never,
    "You made it": never, "You didn't:": lambda p: True, "Leave your drive": never,
}
# Links that lead only to some points of a section.
POINTS = {
    "do points 2 to 7 of [Erase a drive": range(2, 8), "do points 2 to 8 of [Erase a drive": range(2, 9),
    "do points 1 to 5 of [Lock someone out]": range(1, 6), "do the rest of [Lock someone out]": range(1, 14),
    "do points 1 to 3 of [Replace the drive]": range(1, 4), "that is the new one from point 1 of [Replace the drive]": (1,), "do points 1 to 4 of [If the online backup is gone]": range(1, 5),
    "do points 3 to 6 of [Restore from Second Copy]": range(3, 7), "do points 2 and 3 of [Use a new Mac]": (2, 3), "do points 1 and 2 of [Lock someone out]": (1, 2),
    "Do points 7 and 8 of [Lock someone out]": (7, 8),
    "do points 5 and 6 of [Use a new Mac]": (5, 6), "as in point 5 of [Use a new Mac]": (5, 6), "as in [Use a new Mac](#use-a-new-mac), point 5": (5, 6),
}
# A sentence, when it applies (None means always), and what it does: "go" follows its links, "run" runs its commands, "see" does nothing.
MEANINGS = [
    # Erase a drive and encrypt it
    (r"^Do \[Save an unlocked drive\].* instead", last_password_lost, "go"),
    (r"^Otherwise eject and unplug every other", lambda p: not last_password_lost(p), lose("drive open")),
    (r"^\*\*Erase only a drive that holds|^\*\*Everything on it will|^(Then c|C)lick \*\*Erase|^Before you click \*\*Erase", None, "see"),
    (r"^Eject the drive, unplug it and connect|^If the password is refused, compare both copies", None, "see"),
    # Save your inventory
    (r"^The first time, and whenever you can't find", lambda p: not p.readable("Records"), "go", gain("Records"), set_password("Records", "Drive")),
    (r"^RUN rrbackup records", None, "run"), (r"^Eject the stick|^To use the copy", None, "see"),
    # Save an unlocked drive, and the same from an unsafe Mac
    (r"^Use this only if the first two points of", None, "see"),
    (r"^\*\*If this Mac may hold malware, turn off its Wi-Fi|^\*\*Turn off this Mac's Wi-Fi", lambda p: p.unsafe, isolate),
    (r"^\*\*If this Mac may hold malware,\*\* do", lambda p: p.unsafe and not p.hidden, "go", lambda p: setattr(p, "leaving", True)),
    (r"^If there is no internet connection, wait until", None, gain("internet")), (r"^Then do points 2 and 3 of \[Use a new Mac\]", None, "go"), (r"^If you can't install rrbackup there, change nothing", lacks("rrbackup"), lambda p: setattr(p, "limited", True)),
    (r"^On the Mac you trust, run `rrbackup passwords`", None, "run"), (r"^Copy only its \*\*Drive\*\* onto a separate", None, new_passwords("Temporary")),
    (r"^Each time, unplug every other drive from that Mac", None, "go"),
    (r"^Name the first one `Rescue` and use the \*\*temporary", None, gain("Rescue"), lambda p: p.opens.update(Rescue=p.secret("Temporary"))),
    (r"^Give the second one the name of the drive", None, make_drive), (r"^Then eject both\.|^Eject \*\*only `Rescue`|^Then shut the (unsafe )?Mac down|^Erase neither the old drive nor", None, "see"),
    (r"^Connect only `Rescue` to the unsafe Mac and unlock it there", None, type_on_unsafe_mac), (r"^Open `Rescue` and press", None, fill_rescue),
    (r"^Copy everything from `Rescue` to the second drive", None, need("Rescue files"), lambda p: (p.unlock("Rescue"), fill_drive(p), set_password("drive", "Drive")(p))),
    (r"^Run `rrbackup compare` there too", None, "run"),
    (r"^The files may be readable only there", None, "see"), (r"^Take two sheets of paper and copy \*\*Drive", None, new_passwords("Drive")),
    (r"^If rrbackup isn't installed on this Mac", lacks("rrbackup"), "go"), (r"^In a second Terminal window, run", None, "run"),
    (r"^\*\*If you have another Mac that you trust,", None, "go", make_drive),
    (r"^Then connect the empty drive and do points 2 to 7", None, "go", make_drive), (r"^\*\*Skip its first point", None, "see"),
    (r"^Eject \*\*only the new drive", None, "see"),
    (r"^Open the new drive and press \*\*Command-V\*\*\. Wait|^Open the new drive and press \*\*Command-V", None, lambda p: (fill_drive(p), set_password("drive", "Drive")(p))),
    (r"^Only now may the old drive be ejected", None, lambda p: p.open & {"a comparison of the files that were copied by hand"} and p.fail("gives up the old drive before the copy was compared")),
    # The Mac may not be safe
    (r"^Eject and unplug every drive, unless", lambda p: not last_password_lost(p), lose("drive open")),
    (r"^In that case, first do \[Save", last_password_lost, "go"),
    (r"^Continue on another Mac that you trust", None, "go"), (r"^(?!.*[Dd]on't erase).*[Ee]rase (the old|the|this) Mac", None, erase_old_mac),
    # Use a new Mac
    (r"^\*\*You have already started a new backup on this Mac", None, "see"),
    (r"^If the old Mac was stolen or may not be safe, or if you can't find Sheet 2", some(old_mac, happened("Sheet 2 is lost")), "go"), (r"^Do \[step 1\]", None, "go"),
    (r"^Don't make new passwords yet", None, "see"), (r"^If you can't get that either, use", lambda p: not can_install(p), "go"),
    (r"^\*\*The drive is broken or lost too", None, "go"), (r"^\*\*You have a saved inventory and its value", None, "go"),
    (r"^If your record is newer or its number is higher", never, "go"), (r"^RUN rrbackup reconnect", None, "run"),
    (r"^If rrbackup showed a new value, \[save", got("records", "value"), "go"),
    (r"^Then run `rrbackup backup`, copy the `Backup` line into your record and save", got("records"), "run", lambda p: p.go("README.md", "save-your-inventory")),
    (r"^(If the drive is a new one, t|T)ype `REPLACED`", None, "see"),
    # Restore files
    (r"^RUN rrbackup find", None, "see"), (r"^RUN rrbackup restore$", None, "run"), (r"^Open the files before you delete", None, "see"),
    (r"^Then run `rrbackup backup` and \[save", None, "run", "go"), (r"^To prove that no backup is missing or was changed", None, "see"),
    (r"^\*\*`NOT EVERYTHING IS AS IN THE BACKUP`|^A link in there can still open an original", None, "see"),
    # Replace the drive
    (r"^Encrypt it as in \[Erase a drive", None, "go", make_drive),
    (r"^If someone may know that password, use a new one", known("drive"), new_passwords("Drive"), make_drive),
    (r"^\*\*From the online backup:", None, "run"), (r"^Choose the newest `complete` backup", None, "see"),
    (r"^\*\*If that is gone or damaged, from Hetzner's|^\*\*If nothing is left online, or without", None, "go"),
    (r"^Go back to the top level|^Delete it only if it is empty", None, "see"),
    (r"^\*\*This is a new Mac that has no records yet", None, "go"),
    (r"^\*\*Anything else:\*\* if you can't find the last `Inventory", lacks("value"), "go"),
    (r"^Then run `rrbackup backup`\.$", None, "run"), (r"^After `BACKUP COMPLETE`, copy", None, "go"),
    # Restore from Second Copy
    (r"^\[Erase and encrypt it\].*, and give it exactly the same name", None, "go", make_drive),
    (r"^Connect `Second Copy` and unlock it with", None, lambda p: p.unlock("Second Copy")),
    (r"^RUN rrbackup compare$", None, "run"), (r"^RUN same_files", None, lambda p: p.open.discard("a comparison of the files that were copied by hand")), (r"^Eject and unplug `Second Copy`", None, "see"),
    (r"^In \[Replace the drive\].*, only the last point", None, replaced_by_hand),
    # Verified recovery
    (r"^RUN rrbackup recover", None, "run"), (r"^The rest is the same as in", None, "see"),
    (r"^If all of them are in your paper record|^If not, see \[Unknown", None, "see"), (r"^\*\*Backups that are missing:", None, "go"),
    # If the online backup is gone
    (r"^It permanently deletes everything newer|^Delete no snapshot|^\*\*Never use the restore or rollback", None, "see"),
    (r"^\*\*Turn off automatic snapshots", None, no_new_snapshots), (r"^If your drive is broken or lost, that is the new one", drive_gone, "go"),
    (r"^RUN rrbackup rescue", lacks("drive", "all files"), "run"), (r"^If no snapshot has what you need, use", never, "go"),
    (r"^If someone may have deleted the backup, (first )?do", attacked, "go"), (r"^If you know why it is gone", None, "see"),
    (r"^If your drive is broken or lost, (finish|do) \[Replace", happened("the drive is broken"), "go"), (r"^Then \[start a new backup\]", None, "go"), (r"^Then \[save your inventory\]", got("records", "value"), "go"),
    (r"^Run `rrbackup list` once more", None, need("Mac", "rrbackup")), (r"^Get what you need with \[Restore files\]", never, "go"),
    # Lock someone out
    (r"^Log in (at|to) (the )?\[", None, account), (r"^Change the password(, and end all other sessions if that is offered)?\.", None, new_account_password),
    (r"^If you have neither, (ask Hetzner|open a ticket)", None, "see"),
    (r"^So (turn two-factor authentication off and on|untick)", known("second factor"), new_second_factor),
    (r"^Write the new (recovery key|secret or recovery code) on both", None, "see"),
    (r"^Turn off \*\*External Reachability\*\* and \*\*SSH", None, close_storage), (r"^Delete none|^Delete nothing", None, "see"),
    (r"^Click your username, then \*\*Password\*\*, and set a long new one", None, interim_password),
    (r"^Say that someone may have had access to (your Storagebox|this Storage Box), and ask", None, end_connections),
    (r"^If (Hetzner|HostBrr) can't do it or doesn't answer", never, "go"), (r"^\*\*Leave everything off until", None, "see"),
    (r"^Turn on \*\*SSH Support.* again, but \*\*only for the Storage Box itself", None, open_storage(False)),
    (r"^Turn on \*\*SSH Support.* for your own sub-account", None, open_storage(True)), (r"^Someone may have logged in with one of them", None, close_again),
    (r"^If backups were deleted or damaged, or may have been", None, no_new_snapshots), (r"^If you turned off automatic snapshots", None, "see"),
    (r"^Remove everything you don't recognize|^Delete everything there that you didn't make", None, clean("other ways in")),
    (r"^On a Mac you trust, with \[rrbackup installed\]", None, "see"), (r"^If you have none, first do points 2 and 3", lambda p: p.unsafe and not p.hidden or not p.has >= {"Mac", "rrbackup"}, "go"),
    (r"^Run `rrbackup passwords`( and type `HostBrr`)?\.$", None, "run"), (r"^Copy only the new \*\*", None, lambda p: new_passwords("Access", *["Main"] * (p.provider == "hetzner"))(p)),
    (r"^If rrbackup can't be installed, do \[Restore without", lacks("rrbackup"), "go"),
    (r"^In Hetzner Console, use \*\*Reset Password|^In DirectAdmin, change the password (from point 3|that you set in)", None, account, set_password("main login", "Main"), set_password("login", "Access")),
    (r"^If it lists any, type `DISABLE`", None, "see"), (r"^RUN rrbackup keys", None, "run"),
    (r"^If you still have Sheet 1, run `rrbackup list`", lambda p: p.readable("online"), "run"),
    (r"^If backups are gone, go to \[If the online", lacks("online"), "go"),
    (r"^\*\*Drive or Copy,\*\* for example", None, "run", drive_passwords), (r"^Eject the drive, connect it again and unlock it from paper before", None, replug),
    (r"^RUN sudo fdesetup changerecovery", None, new_vault_key), (r"^RUN sudo fdesetup validaterecovery|^Only after the answer `true`", None, "see"),
    (r"^\[[Ss]tart a new backup\]\(#start-a-new-backup\)\.$", None, "go"),
    (r"^Turn off \*\*External Reachability\*\*, ask|^Ask HostBrr support to suspend", None, "see"),
    # A sheet or your phone is lost
    (r"^If a drive with your files is still unlocked and you can't find", last_password_lost, "go"),
    (r"^Then do \[Lock someone out\].*, write what changes on both", None, "go"), (r"^If you do, write new sheets now", never, "go"),
    (r"^Do \[Lock someone out\].*, which ends with a new backup", None, "go"), (r"^\[Lock someone out\].* gives you new passwords", None, "go"),
    (r"^Get the installer's SHA-256 from whoever", None, lambda p: setattr(p, "paper", p.paper | {"installer"})),
    (r"^Run `rrbackup list` on the Mac that makes the backups", lambda p: "records" in p.has and not cannot_continue(p), "run", gain("paper record")),
    (r"^\*\*The phone with the authenticator app:", None, "go"), (r"^If passwords were saved on the phone, do the rest too", happened("the phone is lost with"), lambda p: p.go("RECOVERY.md", "lock-someone-out")),
    (r"^When you only change to a new phone", None, "see"),
    # Replace Second Copy or Records
    (r"^\[Erase and encrypt it\].*Copy\*\* password and name it", None, "go", gain("Second Copy"), set_password("Second Copy", "Copy")),
    (r"^Do \[Renew the offline copy\]", None, "go"), (r"^If it was stolen, whoever also finds the Copy", known("Second Copy"), "see"),
    (r"^\[Erase and encrypt it\].*Drive\*\* password and name it `Records`", None, "go", gain("Records"), set_password("Records", "Drive")),
    (r"^Then run `rrbackup records` and enter", got("value"), "run"),
    # Start a new backup
    (r"^If someone may know one of your passwords, or if you don't know why", lambda p: bool(p.known & set(p.opens.values()) or p.traces), "go"),
    (r"^If the old backup was deleted or damaged, also turn off automatic", lambda p: p.pushing, no_new_snapshots),
    (r"^\*\*Don't erase any drive for this", None, "see"),
    (r"^If the drive is broken or gone, first do points 1 to 3", drive_gone, "go"),
    (r"^If only some files are damaged or gone, first do points 1 to 4", every(lacks("all files"), got("drive")), lambda p: get_files(p)), (r"^RUN \[ ! -e ~/.rrbackup \] \|\| mv", None, set_aside),
    (r"^Run `rrbackup passwords` and copy the new", None, "run", lambda p: new_passwords("Keys", "Access", *["Main"] * (p.provider == "hetzner"))(p)),
    (r"^If you have lost one of these, take the new one from the same set", None, lambda p: [new_passwords(name)(p) for name in ("Drive", "Copy") if not p.secret(name) or p.secret(name) in p.known]),
    (r"^Do \[step 5\]", None, "go"), (r"^Then do \[step 6\]", None, "go"), (r"^Do \[step 8\].* from its second point", None, "go"),
    (r"^If you can't open `Second Copy` any more, or if", None, "see"), (r"^To get files from the old|^If its backups no longer match", None, "see"),
    # Messages that lead to a way back
    (r"^\*\*Leave `Second Copy` unplugged", None, "see"), (r"^Eject and unplug your drive too, unless you can't find its password", lambda p: not last_password_lost(p), lose("drive open")),
    (r"^If you suspect malware on this Mac, or if you find no other", old_mac, "go"),
    (r"^\[Lock someone out\]\(#lock-someone-out\)\.$", None, "go"), (r"^RUN rrbackup check --data-only", got("online"), "run"),
    (r"^Go to \[If the online backup is gone\]", lacks("online"), "go"),
    (r"^Follow the steps in \[Backups are missing\]", None, "go"),
    (r"^If you have not made a backup of your drive yet, run", never, "run"),
    (r"^If you didn't save the value of the last backup", every(lacks("value"), got("records", "earlier values")), "run"),
    (r"^Then follow \[Verified recovery\]", every(lacks("records"), has_inventory), "go"),
    (r"^If you have no saved inventory, use `rrbackup reconnect`", lacks("records"), "go"),
    (r"^Go to \[The Mac may not be safe\]", old_mac, "go"),
    (r"^Then continue as in point 5 of", None, "go"),
    (r"^Run `rrbackup backup` and then `rrbackup check`", got("online"), "run"), (r"^In Hetzner Console, open the Storage Box, then \*\*Snapshots\*\*, and turn off", None, no_new_snapshots),
    (r"^If you don't know what caused it, first do \[Lock", None, "go"), (r"^If you need files from the backup, run", drive_gone, "see"),
    (r"^RUN rrbackup restore --salvage|^For the rest, see \[If the online", never, "run"),
    (r"^If they are damaged, do \[The Mac may not be safe\]", None, "go"),
    (r"^\[Replace the drive\]\(#replace-the-drive\), and get the listed files", None, "go"),
    (r"^Run `rrbackup backup` again until", None, "run"),
    # Only words about something, or steps in a case that this test doesn't play
    (r"^If it is right on paper, set it again in Hetzner Console|^In Hetzner Console, create a new sub-account|^Write its username on Sheet 2, then run", None, "see"),
    (r"^Rename that folder, for example|^Until then, you can \[restore without|^Run `rrbackup backup` again\.|^Then run `rrbackup backup` again and type", None, "see"),
    (r"^If the newest backup isn't yours|^\*\*You (made it|added it yourself)|^\*\*It is there at the first setup|^Then run `rrbackup start` again", None, "see"),
    (r"^Ask \w+ to tell you what is in the folder|^The keys are renamed|^Someone who is already connected|^Look for the missing files in an older", None, "see"),
    (r"^But anyone can rename a folder|^Type `ANYWAY` only if you know why|^A \[new backup\]\(#start-a-new-backup\) ends that|^If the last line isn't `This backup is marked", None, "see"),
    (r"^To get a complete backup, see|^If the message was `Operation not permitted`|^Quit apps that use the drive, run", None, "see"),
    (r"^\*\*`macOS doesn't say which", None, replug),
    (r"^If you have replaced it, run|^Run `rrbackup restore`, press Return for everything, and compare|^\[erase an empty drive\]", None, "see"),
    (r"^(They|Whoever knows it) could (log in and )?delete the backup while|^At the same time, ask HostBrr to remove|^\*\*`CHANGED DURING|^It names everything that it leaves out", None, "see"),
    (r"^RUN new_password", None, "see"), (r"^If one is missing, see \[Backups are missing\]", never, "go"), (r"^First do \[Get a safe login\]", lambda p: p.shut, "go"), (r"^\*\*If you have done the first points of|^\*\*Never (set an old password again|turn on a login whose)|^If \[Get a safe login\]", None, "see"),
    # Get a safe login
    (r"^Use this only after points 1 to 5|^In Hetzner Console, check that \*\*SSH Support\*\* and|^Check that HostBrr has confirmed", None, "see"),
    (r"^Do \[Make a new password without rrbackup\]", None, "go"), (r"^Do points 7 and 8 of \[Lock someone out\]", None, "go"),
    (r"^Turn on \*\*SSH Support.*, but \*\*only for the Storage Box itself", None, open_storage(False)),
    (r"^Go back to point 1 of \[Restore without|^As soon as your files are back, turn off|^When (you|your files).* (can|again).*do the rest of", None, "see"),
    # Without rrbackup. BY-HAND.md is one path from top to bottom, and by_hand_paths follows it.
    (r"^If rrbackup is not installed on this Mac, do \[step 1\]|^Do \[step [37]\]\(BY-HAND|^Open a new Terminal window and paste the first block in \[step 2\]\(BY-HAND", None, "see"),
    (r"^RUN (get_tools|new_password|box|set_up|choose|upload|finish|check_all|find_files|compare_both)\(\) \{|^RUN read -r \"SID", None, "see"),
    (r"^So you can \[change between the two\]|^By hand, \[you do those checks\]|^\[Step 3\]\(README\.md.* has a table|^Do \[step [145]\]\(README", None, "see"),
    (r"^If it tells you to move to a new drive, compare the two with the block|^If your own drive was already .* as in point 6 of|^Do points 9 and 10 of \[step 8\]|^Then eject and unplug `Second Copy`", None, "see"),
    (r"^Then rehearse the worst case|^Restore it to a spare drive, \[erased|^\| Every year \| Rehearse a loss\. On another|^Use an additional drive, \[erased|^If anything looks wrong, delete nothing|^For its commands, see|^\| `rrbackup keys` \|", None, "see"),
    (r"^See \[(Server identity|SSH keys|Files could not be read)\]|^Only if \[Get a safe login\]|^\[Erase an empty drive\].*Case-sensitive|^After a restart, begin with step 3", None, "see"),
    (r"^`Complete: yes` means|^If far more are changed than you changed|^\*\*If they are different, stop\*\* and|^If you won't do another step now, type `exit`|^If the same part fails again, see", None, "see"),
    (r"^Compare with your paper record: a line|^(Eject|Unplug) `Second Copy`( and keep it|, connect it again)|^For any other file, keep everything|^Then close the Terminal window and eject", None, "see"),
    (r"^If you need it one day, see \[Restore from Second|^\*\*To rrbackup on any other Mac|^After that, \[save your inventory\]", None, "see"),
    (r"^This removes the program|^RUN sudo rm -rf /Library|^Remove the records only if|^First open your files on another|^RUN rm -rf ~/.rrbackup", None, "see"),
    (r"^\| `(What setup created online|This backup is from a case|is complete was changed|Operation not permitted|An access control list|These backups were made from|only in the copy|The drive changed)", None, "see"),
]
USED = set()
# The rows of the first table, and when someone would see that a row fits.
ROWS = (
    ("A drive with your files is unlocked right now", last_password_lost),
    ("There is no internet connection", lambda p: "internet" not in p.has and "drive" not in p.has and p.readable("Second Copy")),
    ("The Mac may hold malware", happened("the Mac may be infected")), ("The Mac is broken, lost or stolen", happened("the Mac is broken", "the Mac is stolen")),
    ("You can't find a sheet", some(happened("Sheet", "the phone"), lacks("paper record"))), ("Someone may know a password", lambda p: attacked(p) or not p.hidden and bool(p.known & set(p.opens.values()))),
    ("The drive is broken or lost", happened("the drive is broken")), ("The online backup was deleted", happened("the online backup is")),
    ("You can't find the last `Inventory", lacks("value")), ("`Second Copy` or `Records` is broken", lambda p: not p.readable("Second Copy") or not p.readable("Records")),
    ("Files were deleted, changed", lacks("all files")), ("You need a file that exists only on", never),
    ("You saved an inventory and want proof", never), ("rrbackup shows a message", never),
)
# A message can also be the first sign of trouble. Then the person starts at its section, before the table.
MESSAGES = {"backups-are-missing": "the online backup is gone", "unknown-backups": "the Mac may be infected", "unusual-changes": "the Mac may be infected",
            "damaged-records-on-this-mac": None, "damaged-backup": "the online backup is damaged", "ssh-keys": SSH_KEY, "files-could-not-be-read": "the drive is broken", "inventory-does-not-match": "every value is lost"}


# With these, rrbackup shows no message at all.
ANY_TIME = {"backups-are-missing", "damaged-backup", "damaged-records-on-this-mac"}  # Also if nothing is left online.
SILENT = {"the Mac is broken", "the Mac is stolen", "there is no internet"}


def follow_table(p, pages):
    rows = [line for point in next(iter(pages["RECOVERY.md"].values())) for line in point["text"] if line.startswith("| ") and "---" not in line][1:]
    assert len(rows) == len(ROWS) and all(words in row for row, (words, _) in zip(rows, ROWS)), "The first table and ROWS differ"
    for row, (words, fits) in zip(rows, ROWS):
        if fits(p) and not p.limited:
            p.trail.append(f"== {words}")
            for _, name in LINK.findall(row):
                p.go("RECOVERY.md", name)
        if words.startswith("There is no internet"):
            p.gain("internet")


def judge(p):
    """What must be true in the end."""
    p.trail.append("== the end")
    if not p.copies():
        p.fail("no readable copy of the files is left")
    if p.limited:
        if p.shut and not p.hidden and p.traces - {"SSH keys"}:
            p.fail(f"an intruder may still have {', '.join(sorted(p.traces))}")
        return
    for place in ("drive", "Second Copy", "Records", "online"):
        if not p.readable(place):
            p.fail(f"{place} was never replaced")
    for thing, secret in p.opens.items():
        if thing == "Rescue":  # Its password is known, and it opens nothing else.
            continue
        if thing != "snapshots" and secret in p.known:
            p.fail(f"someone else can still use the password of: {thing}")
        elif thing not in ("snapshots", "account") and secret not in p.paper:
            p.fail(f"the password of this is on no sheet: {thing}")
    for thing in ("Mac", "rrbackup", "records", "value", "phone", "paper record"):
        if thing not in p.has:
            p.fail(f"never brought back: {thing}")
    for thing in p.open:
        p.fail(f"never done: {thing}")
    if p.traces:
        p.fail(f"an intruder may still have {', '.join(sorted(p.traces))}")
    if "all files" not in p.has and p.could_restore:
        p.fail("deleted files were never brought back")
    if "installer" not in p.paper:
        p.fail("the installer's SHA-256 is on no sheet")


def play(provider, pages, losses, message=None):
    """One story. Returns the person, or None if nothing could have helped."""
    p = Person(provider, pages, losses)
    if not p.copies() or not p.copies() - {"online"} and "internet" not in p.has:
        return None
    # What a message is about shows only when rrbackup runs. Until then, the person does the other rows.
    p.message, p.hidden = message, {MESSAGES.get(message)} - {None}
    try:
        follow_table(p, pages)
    except Message:
        pass
    except Unknown:
        return None
    p.could_restore = bool(p.copies() - {"drive"})
    if message:
        due, p.message, p.hidden, p.path = p.message, None, set(), []
        if due:
            p.shut = False  # What was done before can have been watched.
            # Something new. So the person does what fits again, except for a drive that is replaced already.
            p.trail.append(f"== message: {message}")
            p.done = {key for key in p.done if key[1] == "replace-the-drive" and key[2] < 4}
            p.go("RECOVERY.md", message)
        follow_table(p, pages)
    judge(p)
    return p


def stories(most=4):
    """Up to four losses at once, or a message together with up to three more."""
    both = {"the online backup is gone", "the online backup is damaged"}
    known = [found for count in range(most + 1) for found in itertools.combinations([loss for loss in LOSSES if loss != SSH_KEY], count)
             if not both <= set(found)]
    yield from ((found, None) for found in known)
    for message, cause in MESSAGES.items():
        for found in known:
            together = set(found) | {cause} - {None}
            possible = message in ANY_TIME or not any("online backup" in loss for loss in found)
            if len(found) < most and possible and not set(found) & SILENT and not both <= together:
                yield tuple(sorted(together)), message


def every_instruction(pages):
    """Each instruction has a meaning here, also in sections that no story reaches."""
    for (folder, page), found in pages.items():
        for name, points in found.items():
            if page == "README.md" and name not in ("erase-a-drive-and-encrypt-it", "save-your-inventory") or name.startswith("get-your-files"):
                continue
            points = list(points)
            while points:
                point = points.pop()
                points += point["inside"]
                for sentence in sentences("\n".join(point["text"])):
                    try:
                        meaning_of(sentence)
                    except Wrong as problem:
                        raise SystemExit(f"{folder}/{page}, {name}: this sentence {problem}")


# What each block of BY-HAND.md may use although no block before it in the same path has made it. FOUND belongs to a point that
# someone skips who restores everything.
UNMADE = {"FOUND", "FOUNDIN"}
# What the points of step 8 in the guide are about to which this page sends someone.
NUMBERS = {6: "If your own drive was already encrypted", 9: "Put each sheet in its own envelope", 10: "If you moved your files to a new drive in step 4"}
# The rows of its first table, with every order of steps that the row describes.
PATHS = {"Set up a backup from the beginning": ("1 to 9, in this order", [range(1, 10)]), "Back up again": ("3, then 5", [(3, 5)]), "Check all stored data": ("3, then 6", [(3, 6)]),
         "Get files back": ("3, then 7. On another Mac, do step 1 first.", [(3, 7), (1, 3, 7)]), "Renew your offline copy, `Second Copy`": ("3, then 7 and 8", [(3, 7, 8)])}


def by_hand_paths(text, readme):
    """Whoever follows a row of the table has everything that a block needs from the blocks before it. A new Terminal window, and the
    clean shell of step 3, know nothing of what was before."""
    table = dict(re.findall(r"(?m)^\| (?!What you want|---)(.+?) \| (.+?) \|$", text.partition("\n## ")[0]))
    assert table == {name: order for name, (order, _) in PATHS.items()}, table
    steps = {int(title[5]): lines for title, lines in sections(text).items() if re.match(r"step-\d-", title)}
    assert list(steps) == list(range(1, 10)), list(steps)
    function = r"(?ms)^( *)([a-z_]+)\(\) *\{(?: ([^\n]*)\}$|\n(.*?)^\1\}$)"

    def blocks(number):
        """The blocks of a step, each with whether it begins in a new shell."""
        parts = re.split(r"(?ms)^ *```z?sh\n(.*?)^ *```$", "\n".join(steps[number]))
        return [(re.sub(r"(?m)^ *#.*$", "", body), "a new Terminal window" in before) for before, body in zip(parts[::2], parts[1::2])]
    everything = "\n".join(body for number in steps for body, _ in blocks(number))
    functions = {name for _, name, *_ in re.findall(function, everything)}

    eighth = {point["number"]: point["text"][0] for point in outline(sections(readme)["step-8-prove-that-you-can-restore"])}
    assert all(eighth[number].startswith(words) for number, words in NUMBERS.items()) and max(eighth) == 10, eighth
    # Its last step names other ways, for every week, month and year.
    regular = [tuple(map(int, re.findall(r"\d", found))) for found in re.findall(r"[Dd]o steps (\d(?:(?:, | and )\d)*)", "\n".join(steps[9]))]
    assert {(3, 5), (1, 3, 7), (3, 5, 6, 7, 8)} <= set(regular) or {(3, 5), (1, 3, 7), (3, 6), (3, 5, 7, 8)} <= set(regular), regular
    given = {"HOME", "TERM", "LANG", "PATH", "TZ"}

    def sets(code):
        return set(re.findall(r"(?<![\w$#{-])([A-Z]+[0-9]?)(?==|\?|\+=| in )", code)) - given

    def uses(code):
        called = {word for word in functions if re.search(rf"(?m)(?:^|[;({{!|&]|\$\(|\b(?:then|else|if|do|while|elif)\b) *{word}(?=[ ;)\n|])", code)}
        return called | set(re.findall(r"\$\{*#?([A-Z]+[0-9]?)\b", code)) - given
    assert len(functions) > 15 and {"box", "list", "drive", "pick", "ask"} < functions and {"READY", "WRITE", "LIST", "MADE", "CHOSEN", "SHOW"} < sets(everything), functions
    count = 0
    for name, (_, orders) in {**PATHS, "Step 9": ("", regular)}.items():
        for order in orders:
            there, bodies = set(), {}
            for number in order:
                for body, new in blocks(number):
                    if new or body.lstrip().startswith("env -i "):
                        there, bodies = set(), {}
                    bodies.update({name: one or more for _, name, one, more in re.findall(function, body)})
                    # What stands in a function is needed, and made, when that runs.
                    outside = re.sub(function, "", body)
                    needed, looked = uses(outside), set()
                    there |= sets(outside)
                    while needed & bodies.keys() - looked:
                        part = (needed & bodies.keys() - looked).pop()
                        looked.add(part)
                        needed |= uses(bodies[part])
                        there |= sets(bodies[part])
                    missing = needed - bodies.keys() - there - UNMADE
                    assert not missing, f"{name}: a block of step {number} needs {sorted(missing)}, which nothing before it has made"
                    count += 1
    return count


def main():
    pages = {(folder, name): {title: outline(lines) for title, lines in sections((ROOT / folder / name).read_text()).items()}
             for folder in ("hetzner", "hostbrr") for name in ("README.md", "RECOVERY.md", "BY-HAND.md")}
    every_instruction(pages)
    ordered = sum(by_hand_paths(*((ROOT / folder / name).read_text() for name in ("BY-HAND.md", "README.md"))) for folder in ("hetzner", "hostbrr"))
    unused = [words for words, *_ in MEANINGS if words not in USED]
    assert not unused, f"No sentence in the guides fits these any more: {unused}"
    played, kinds = 0, {}
    for provider in ("hetzner", "hostbrr"):
        guide = {name: found for (folder, name), found in pages.items() if folder == provider}
        if sys.argv[1:]:
            person = play(provider, guide, sys.argv[1:])
            print(f"--- {provider}", *(person.trail + [f"WRONG: {what}   at: {where}" for what, where in person.wrong] if person else ["nothing could help"]), sep="\n")
            continue
        for found, message in stories():
            person = play(provider, guide, found, message)
            played += bool(person)
            for what, where in person.wrong if person else ():
                kinds.setdefault((what, where), []).append((provider, found, message))
    for (what, where), cases in sorted(kinds.items(), key=lambda item: -len(item[1])):
        print(f"{len(cases)}x {what}\n     at: {where[:200]}\n     such as: {min(cases, key=lambda case: len(case[1]))}")
    if kinds:
        sys.exit(f"The guides go wrong in {len(kinds)} ways")
    if not sys.argv[1:]:
        print(f"PASS guides: {played:,} stories of loss and theft, followed step by step to the end, and {ordered} blocks in the order of BY-HAND.md")


if __name__ == "__main__":
    main()
