"""The first copy of a repository, when several requests need it at once or an earlier one was cut off."""
import tempfile, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import localgit
from tests.helpers import git
from tests.stand_in import Bare

origin, repo, cache = Bare(), {"name": "acme/orders"}, Path(tempfile.mkdtemp())
real, clones = localgit.run, []


def slow(*args, **more):
    if "clone" in args:
        clones.append(args)
        time.sleep(0.2)
    return real(*args, **more)


localgit.run = slow
with ThreadPoolExecutor(4) as pool:
    paths = list(pool.map(lambda _: origin.bare_clone(repo, cache), range(4)))
assert len(set(paths)) == 1 and len(clones) == 1, "the others wait for the first"
assert real("git", "-C", paths[0], "rev-parse", "HEAD") == git("rev-parse", "HEAD")

cache = Path(tempfile.mkdtemp())
left = cache / "repos/acme/orders.partial"
left.mkdir(parents=True)
(left / "HEAD").write_text("cut off")
path = origin.bare_clone(repo, cache)
assert real("git", "-C", path, "rev-parse", "HEAD") == git("rev-parse", "HEAD") and not left.exists(), "what an earlier try left is replaced"
localgit.run = real
