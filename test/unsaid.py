"""Leave out or garble every single thing that macOS, restic and rclone say. rrbackup reads their answers. If one of them is
silent about something that matters, or says it in another way than expected, that must never count as good news.

This is tried when all is well, and when something is wrong that the answers should reveal."""
import collections
import json
from pathlib import Path
import random
import sys
import traceback

sys.path.insert(0, str(Path(__file__).resolve().parent))
from meanwhile import COMMANDS, attempt, names, try_all

GONE = object()


class Heard(dict):
    """An answer that remembers what the program has looked at. The program may not go on if that isn't there."""
    missed = set()

    def look(self, key):
        if key not in self.keys() or super().get(key) is None:
            Heard.missed.add(key)

    def get(self, key, default=None):
        self.look(key)
        return super().get(key, default)

    def __getitem__(self, key):
        self.look(key)
        return super().__getitem__(key)


def heard(answer):
    if isinstance(answer, list):
        return list(map(heard, answer))
    return Heard({key: heard(value) for key, value in answer.items()}) if isinstance(answer, dict) else answer


def places(answer, path=()):
    """Every key in an answer, with the keys that lead there, and what is there."""
    if isinstance(answer, list):
        for item in answer:
            yield from places(item, path)
    elif isinstance(answer, dict):
        for key, value in answer.items():
            yield (*path, key), value
            yield from places(value, (*path, key))


def changed(answer, path, value, drive):
    """The same answer, with another value in this place, or with nothing there. drive limits that to one drive."""
    if isinstance(answer, list):
        return [changed(item, path, value, drive) for item in answer]
    if not isinstance(answer, dict) or drive and answer.get("Name", drive) != drive:
        return answer
    if len(path) > 1:
        return {key: changed(item, path[1:], value, drive) if key == path[0] else item for key, item in answer.items()}
    return {key: value if key == path[0] else item for key, item in answer.items() if key != path[0] or value is not GONE}


def decoded(text):
    """The JSON in the output of a program, and how to write it again. Some of it is one value and some is one for each line."""
    try:
        return json.loads(text), lambda value: json.dumps(value).encode()
    except ValueError:
        pass
    try:
        return [json.loads(line) for line in text.splitlines()], lambda value: b"\n".join(json.dumps(line).encode() for line in value)
    except ValueError:
        return None, None


def answers(command):
    """Everything that is said to this command: who says it, where in the answer, for which drive, and what."""
    found = {}

    def said(what, answer):
        value, _ = decoded(answer) if isinstance(answer, bytes) else (answer, None)
        for path, item in places(value):
            drives = [answer["DeviceIdentifier"]] if what == "info" else [None, "Photos", "Spare", "Records"] if path[0] == "Volumes" and len(path) > 1 else [None]
            for drive in drives:
                found[what, path, drive] = item
        return answer
    problem, promised, _ = attempt(command, said=said)
    assert promised and not problem, (command, problem)
    return found


# Only this answer says it. If it is a lie that could just as well be true, nothing can show that. Anything else must be noticed.
ONLY_SOURCE = {("rclone lsjson", "IsDir"), ("rclone lsjson", "Name"), ("containers", "CryptoMigrationOn")}


def believable(what, path, value, real):
    return (what, path[-1]) in ONLY_SOURCE and type(value) is type(real) and value != ""


def one(job):
    command, name, what, path, drive, value, real = job
    Heard.missed = set()

    def said(asked, answer):
        if asked != what or what == "info" and answer["DeviceIdentifier"] != drive:
            return answer
        content, encode = decoded(answer) if isinstance(answer, bytes) else (answer, heard)
        return encode(changed(content, path, GONE if value == "(nothing)" else value, None if what == "info" else drive))
    title = f"{command}{f', {name}' * bool(name)}: {what} {'.'.join(path)}{f' of {drive}' * bool(drive)} is {value!r}"
    try:
        problem, promised, _ = attempt(command, name, 0, said=said) if name else attempt(command, said=said)
    except Exception as error:
        # An error of the program itself also stops it, so nothing is promised.
        expected = "The program failed by itself" in str(error) or "asked something unexpected" in str(error)
        return None if expected else f"{title}: {traceback.format_exc()}", False
    if promised and not problem and Heard.missed:
        problem = f"macOS didn't say {Heard.missed}, but the program goes on"
    if problem and name and believable(what, path, value, real):
        return None, False
    return problem and f"{title}: {problem}", promised


def main():
    """unsaid.py [seconds] [seed]"""
    seconds, chance, groups = float((sys.argv[1:] or [60])[0]), random.Random(int((sys.argv[2:] or [0])[0])), []
    for command in COMMANDS:
        for (what, path, drive), item in answers(command).items():
            others = ["(nothing)", None, "", "x", 0, 1, [], {}, True, False] + ([item + "x", item[:-1]] if isinstance(item, str) else [])
            for name in [None, *names(command)]:
                groups.append([(command, name, what, path, drive, value, item) for value in others if name or repr(value) != repr(item)])
    # Whether something is missing when all is well comes first, and is always tried in full.
    first = [group for group in groups if not group[0][1]]
    problems, count, total, promised = try_all(first, one, 600, chance)
    more = try_all([group for group in groups if group[0][1]], one, seconds, chance)
    problems, count, total, promised = problems + more[0], count + more[1], total + more[2], promised + more[3]
    kinds = collections.Counter(problem.split("\n")[0] for problem in problems)
    print(f"{'FAIL' if problems else 'PASS'} unsaid: {count:,} of {total:,} answers that were left out or wrong. What the program promised was still true in "
          f"{promised:,}.", *(f"\n  {times}x {kind}" for kind, times in kinds.most_common()))
    sys.exit(bool(problems))


if __name__ == "__main__":
    main()
